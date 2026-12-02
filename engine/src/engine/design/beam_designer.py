"""Beams in the building model (spec 18 step 1b): design every beam line from the takedown's
pattern envelopes with the active code's beam design (shared with the quick beam, through
`design/beam_sections.py`). Orchestration only. Units: N, mm.

Per beam line (founder, spec 18 step 1):
- each span is designed with the beam that makes it; a span made of two beams of different
  sizes is refused (`DesignInputError`): give them one size;
- sagging sections are flanged: the beam's own flange when set, else automatic from the
  slabs bounding it (T with slabs on both sides, L with one; hf = the thinner slab;
  cantilever slabs are not flanges in v1), width from the code (`beam_flange_width`) and
  never more than half the clear distance to the next beam each side. Cantilever spans are
  rectangular;
- hogging sections are rectangular (bw): the smaller of the two beams where sizes differ;
- materials and covers from the project settings, links and bars from `beam_detailing`;
- size suggestions re-analyse the whole line with the added self-weight on every span
  (conservative for a line of several beams) and are stored as messages.

Each beam's result holds the line's load and analysis steps and the design steps of its own
spans, its supports and its span ends.
"""

import math
from dataclasses import dataclass

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import LoadCase, SupportType
from engine.analysis.calc_steps import support_label
from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.codes.base import DesignCode, FlangeWidthInput, SpanType
from engine.design.beam_geometry import Flange
from engine.design.beam_sections import (
    DETAILING_ASSUMPTION_CLAUSE,
    Detailing,
    LineSections,
    SectionSummary,
    Shape,
    design_sections,
    top_bar_assumption,
)
from engine.design.errors import DesignInputError
from engine.design.quick_beam import span_total_N
from engine.design.quick_beam_codes import (
    BS8110BeamInputs,
    EC2BeamInputs,
    QuickBeamCode,
    quasi_permanent_ratio,
)
from engine.design.suggestions import BeamLoading, SpanEnd
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.elements import Beam, FlangeKind, Slab, Wall
from engine.model.panels import Panel, detect_panels, slab_panel
from engine.model.project import Project

OVERLAP_TOLERANCE_mm = 1.0  # a beam takes part in a span when it covers more than this of it


@dataclass(frozen=True)
class BeamDesign:
    beam_id: str
    line_id: str
    result: DesignResult
    sections: tuple[SectionSummary, ...]


def code_inputs(project: Project) -> QuickBeamCode:
    s = project.settings
    if s.code == "EC2":
        return EC2BeamInputs(
            s.ec2.fck_MPa,
            s.ec2.fyk_MPa,
            s.ec2.fywk_MPa,
            s.ec2.delta_c_dev_mm,
            s.beam_detailing.supports_brittle_partitions,
        )
    return BS8110BeamInputs(s.bs8110.fcu_MPa, s.bs8110.fy_MPa, s.bs8110.fyv_MPa, s.bs8110.exposure)


def design_beams(project: Project, code: DesignCode, result: Takedown) -> tuple[BeamDesign, ...]:
    panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    return tuple(d for line in result.lines for d in _design_line(project, code, line, panels))


def _design_line(
    project: Project, code: DesignCode, line: LineAnalysis, panels: dict[str, tuple[Panel, ...]]
) -> tuple[BeamDesign, ...]:
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    xs = [s.x_mm for s in line.line.supports]
    supports = line.model.supports
    spans = line.model.spans_mm
    covering = [_covering(line, xs[s], xs[s + 1]) for s in range(len(spans))]
    for s, ids in enumerate(covering):
        sizes = {(beams[b].b_mm, beams[b].h_mm, beams[b].flange) for b in ids}
        if len(sizes) > 1:
            raise DesignInputError(
                f"{' and '.join(ids)} share span {s + 1} of {line.line.id} with different "
                "sections: give them the same size"
            )
    shared: list[CalcStep] = list(line.steps)  # every beam of the line
    local: list[CalcStep] = []  # one location each: `beam.<id>.<group>.<location>.<key>`
    span_shapes: list[Shape] = []
    for s, ids in enumerate(covering):
        beam = beams[ids[0]]
        flange, flange_steps = _flange(project, code, beam, s, spans, supports, panels)
        span_shapes.append(Shape(beam.id, beam.b_mm, beam.h_mm, flange))
        local.extend(flange_steps)
    support_shapes = [
        _support_shape(beams, covering, i, line.line.id, local) for i in range(len(supports))
    ]
    dead, imposed = _cases(line, "gk"), _cases(line, "qk")
    inputs = code_inputs(project)
    ratios = _ratios(code, inputs, line, dead, imposed, shared)
    gamma = unit_weight_kN_per_m3(project.settings, code)

    def loading(span_index: int, end: SpanEnd | None) -> BeamLoading:
        return BeamLoading(line.model, dead, imposed, gamma, span_index, end)

    d = project.settings.beam_detailing
    designed = design_sections(
        LineSections(
            code=code,
            code_inputs=inputs,
            spans_mm=spans,
            supports=supports,
            result=line.patterns,
            detailing=Detailing(
                project.settings.covers.beam_mm,
                d.link_diameter_mm,
                d.link_legs,
                d.aggregate_mm,
                d.assumed_main_bar_mm,
                d.min_main_bar_mm,
                project.settings.bar_mark,
            ),
            span_shapes=tuple(span_shapes),
            support_shapes=tuple(support_shapes),
            ratios=ratios,
            loading=loading,
            tension_bars={},
        )
    )
    if any(sec.case.face == "hogging" for sec in designed.sections):
        shared.append(top_bar_assumption(line.line.id))
    out = []
    for b in line.line.beams:
        mine = _locations(line, b.beam_id, covering, xs)
        own = tuple(st for st in (*local, *designed.steps) if _at(st) in mine)
        suggestions: tuple[Suggestion, ...] = tuple(
            s for loc, s in designed.suggestions if loc in mine
        )
        sections = tuple(x for x in designed.summaries if x.location in mine)
        result = DesignResult.from_steps((*shared, *own), suggestions)
        out.append(BeamDesign(b.beam_id, line.line.id, result, sections))
    return tuple(out)


def _covering(line: LineAnalysis, a_mm: float, b_mm: float) -> list[str]:
    """Beams of the line covering more than the tolerance of the span from a to b."""
    ids = []
    for b in line.line.beams:
        low, high = sorted((b.start_x_mm, b.end_x_mm))
        if min(high, b_mm) - max(low, a_mm) > OVERLAP_TOLERANCE_mm:
            ids.append(b.beam_id)
    return ids


def _locations(
    line: LineAnalysis, beam_id: str, covering: list[list[str]], xs: list[float]
) -> frozenset[str]:
    b = next(x for x in line.line.beams if x.beam_id == beam_id)
    low, high = sorted((b.start_x_mm, b.end_x_mm))
    spans = [s for s, ids in enumerate(covering) if beam_id in ids]
    places = {f"span{s + 1}{end}" for s in spans for end in ("", "-left", "-right")}
    places |= {
        f"support{support_label(i)}"
        for i, x in enumerate(xs)
        if low - OVERLAP_TOLERANCE_mm <= x <= high + OVERLAP_TOLERANCE_mm
    }
    return frozenset(places)


def _at(step: CalcStep) -> str:
    return step.id.split(".")[3]


def _support_shape(
    beams: dict[str, Beam], covering: list[list[str]], i: int, line_id: str, steps: list[CalcStep]
) -> Shape:
    """Rectangular (bw): the smaller beam where the beams either side differ."""
    sides = [covering[s][0] for s in (i - 1, i) if 0 <= s < len(covering)]
    candidates = sorted({beams[b].id: beams[b] for b in sides}.values(), key=_area)
    beam = candidates[0]
    if len({(c.b_mm, c.h_mm) for c in candidates}) > 1:
        sizes = " and ".join(f"{c.id} {c.b_mm:g}×{c.h_mm:g}" for c in candidates)
        steps.append(
            trace.step(
                id=f"beam.{beam.id}.geometry.support{support_label(i)}.smaller_section",
                group="geometry",
                title=f"Section over support {support_label(i)} of {line_id}",
                clause=DETAILING_ASSUMPTION_CLAUSE,
                formula=f"Beams of different size meet ({sizes}): the smaller section is used",
                template="",
                values={},
                value=f"{beam.id} {beam.b_mm:g}×{beam.h_mm:g}",
                unit="-",
            )
        )
    return Shape(beam.id, beam.b_mm, beam.h_mm, None)


def _area(beam: Beam) -> float:
    return beam.b_mm * beam.h_mm


def _span_type(supports: tuple[SupportType, ...], s: int) -> SpanType | None:
    """None for a cantilever; else simply supported, interior or end (as Table 7.4N)."""
    cantilever = [
        SupportType.FREE in (supports[n], supports[n + 1]) for n in range(len(supports) - 1)
    ]
    if cantilever[s]:
        return None
    if len(supports) == 2:
        pinned = supports == (SupportType.PINNED, SupportType.PINNED)
        return "simply_supported" if pinned else "end"
    neighbours = [n for n in (s - 1, s + 1) if 0 <= n < len(cantilever) and not cantilever[n]]
    return "interior" if len(neighbours) == 2 else "end"


def _flange(
    project: Project,
    code: DesignCode,
    beam: Beam,
    s: int,
    spans: tuple[float, ...],
    supports: tuple[SupportType, ...],
    panels: dict[str, tuple[Panel, ...]],
) -> tuple[Flange | None, tuple[CalcStep, ...]]:
    if beam.flange is not None:  # the engineer's flange wins
        f = beam.flange
        return Flange(f.bf_mm, f.hf_mm, f.flange_kind), ()
    span_type = _span_type(supports, s)
    sides = _slab_sides(project, beam, panels[beam.storey_id])
    if span_type is None or not sides:
        return None, ()
    flange = code.beam_flange_width(
        FlangeWidthInput(
            beam.id, f"span{s + 1}", beam.b_mm, spans[s], span_type, tuple(b for b, _ in sides)
        )
    )
    kind: FlangeKind = "T" if len(sides) == 2 else "L"
    return Flange(flange.bf_mm, min(h for _, h in sides), kind), flange.steps


def _slab_sides(
    project: Project, beam: Beam, panels: tuple[Panel, ...]
) -> list[tuple[float, float]]:
    """(bi, slab thickness) for each side of the beam with a slab: bi is half the clear
    distance to the farthest member of that slab's panel opposite the beam (its widest other
    member taken, conservative)."""
    nodes = {n.id: n for n in project.nodes}
    a, b = nodes[beam.start_node], nodes[beam.end_node]
    length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
    widths = {
        e.id: (e.b_mm if isinstance(e, Beam) else e.thickness_mm)
        for e in project.elements
        if isinstance(e, Beam | Wall)
    }
    sides: dict[int, tuple[float, float]] = {}
    for slab in project.elements:
        if (
            not isinstance(slab, Slab)
            or slab.cantilever is not None
            or beam.id not in slab.boundary
        ):
            continue
        panel = slab_panel(project, slab, panels)
        if panel is None:
            continue
        offsets = [
            ((b.x_mm - a.x_mm) * (p.y_mm - a.y_mm) - (b.y_mm - a.y_mm) * (p.x_mm - a.x_mm)) / length
            for p in panel.polygon
        ]
        far = max(offsets, key=abs)
        other = max((widths[m] for m in panel.members if m != beam.id), default=beam.b_mm)
        clear = abs(far) - beam.b_mm / 2 - other / 2
        side = 1 if far > 0 else -1
        if clear > 0 and side not in sides:
            sides[side] = (clear / 2, slab.thickness_mm)
    return list(sides.values())


def _cases(line: LineAnalysis, symbol: str) -> LoadCase:
    loads = tuple(x for src in line.sources if src.symbol == symbol for x in line.loads[src.key])
    return LoadCase("dead" if symbol == "gk" else "imposed", loads)


def _ratios(
    code: DesignCode,
    inputs: QuickBeamCode,
    line: LineAnalysis,
    dead: LoadCase,
    imposed: LoadCase,
    steps: list[CalcStep],
) -> tuple[float, ...] | None:
    if not inputs.uses_quasi_permanent_ratio:
        return None
    ratios = []
    for s in range(len(line.model.spans_mm)):
        ratio, step = quasi_permanent_ratio(
            code, line.line.id, s, span_total_N(dead, s), span_total_N(imposed, s)
        )
        ratios.append(ratio)
        steps.append(step)
    return tuple(ratios)


__all__ = ["BeamDesign", "code_inputs", "design_beams"]
