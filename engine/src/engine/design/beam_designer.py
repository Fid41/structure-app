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
- hogging sections are designed as bw (the smaller of the two beams where sizes differ)
  but keep a flange of the spans beside them, for the flange-in-tension minimum steel;
- materials and covers from the project settings, links and bars from `beam_detailing`;
- size suggestions re-analyse the whole line with the added self-weight on every span
  (conservative for a line of several beams) and are stored as messages; each is then
  checked on the line with its edit applied and labelled partial where a targeted check
  still fails (`beam_suggestion_check.py`).

Each beam's result holds the line's load and analysis steps and the design steps of its own
spans, its supports and its span ends.
"""

import math
from dataclasses import dataclass, field, replace

from pydantic import JsonValue

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import LoadCase, SupportType
from engine.analysis.calc_steps import support_label
from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.base import DesignCode, FlangeWidthInput, SpanType
from engine.design.beam_geometry import Flange
from engine.design.beam_results import bar_summary, diagram_data, suggestion_data
from engine.design.beam_sections import (
    DETAILING_ASSUMPTION_CLAUSE,
    Detailing,
    LineSections,
    SectionSummary,
    Shape,
    design_sections,
    top_bar_assumption,
)
from engine.design.beam_suggestion_check import checked_line
from engine.design.errors import DesignInputError
from engine.design.quick_beam import span_total_N
from engine.design.quick_beam_codes import (
    BS8110BeamInputs,
    EC2BeamInputs,
    QuickBeamCode,
    quasi_permanent_ratio,
)
from engine.design.suggestions import BeamLoading, SpanEnd
from engine.detailing.bars import BarArrangement
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.elements import BarChoice, Beam, BeamBars, FlangeKind, Slab, Wall
from engine.model.panels import Panel, detect_panels, slab_panel
from engine.model.project import Project

OVERLAP_TOLERANCE_mm = 1.0  # a beam takes part in a span when it covers more than this of it


@dataclass(frozen=True)
class BeamDesign:
    beam_id: str
    line_id: str
    result: DesignResult
    sections: tuple[SectionSummary, ...]
    # where two beams' overrides meet: the designing beam's is used (founder, spec 18 step 2)
    warnings: tuple[str, ...] = ()
    diagram: JsonValue = None  # its spans' BMD/SFD and peaks (`beam_results.diagram_data`)
    suggestions_data: tuple[JsonValue, ...] = ()  # with the edit that applies each
    bars: JsonValue = None  # bottom, top_start, top_end, links (`beam_results.bar_summary`)

    @property
    def element_id(self) -> str:
        return self.beam_id

    def stored(self) -> dict[str, JsonValue]:
        """What the beam stores as `data.design` (spec 18 step 2a)."""
        return {
            "line": self.line_id,
            "max_utilisation": DesignResultModel.from_domain(self.result).max_utilisation,
            "sections": [
                {
                    "location": x.location,
                    "kind": x.kind,
                    "design_value": x.design_value,
                    "d_mm": x.d_mm,
                    "reinforcement": x.reinforcement,
                    "status": x.status,
                    "nominal": x.nominal,
                    "element_id": x.element_id,
                }
                for x in self.sections
            ],
            "suggestions": list(self.suggestions_data),
            "warnings": list(self.warnings),
            "diagram": self.diagram,
            "bars": self.bars,
        }


def code_inputs(project: Project, code: DesignCode | None = None) -> QuickBeamCode:
    """The beam rules of `code` (default: the project's) with the project's materials."""
    s = project.settings
    if (code.name if code else s.code) == "EC2":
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
    gamma = unit_weight_kN_per_m3(project.settings, code)

    def redesign(changed: Project, line: LineAnalysis) -> tuple[BeamDesign, ...]:
        return _design_line(changed, code, line, panels)

    return tuple(
        d
        for line in result.lines
        for d in checked_line(
            project, code, gamma, line, _design_line(project, code, line, panels), redesign
        )
    )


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
        _support_shape(beams, covering, span_shapes, i, line.line.id, local)
        for i in range(len(supports))
    ]
    inputs = code_inputs(project)
    prefix = inputs.section_materials().bar_prefix(project.settings.bar_mark)
    chosen = _Choices(line, beams, covering, prefix)
    tension_bars, legs = chosen.resolve(span_shapes, support_shapes)
    span_shapes = [replace(x, link_legs=legs.get(s)) for s, x in enumerate(span_shapes)]
    local.extend(chosen.steps)
    dead, imposed = _cases(line, "gk"), _cases(line, "qk")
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
                d.max_main_bar_mm,
                d.layer_gap_mm,
            ),
            span_shapes=tuple(span_shapes),
            support_shapes=tuple(support_shapes),
            ratios=ratios,
            loading=loading,
            tension_bars=tension_bars,
        )
    )
    done = {sec.location for sec in designed.sections}
    for location in sorted(set(tension_bars) - done):  # e.g. top bars at a free tip
        owner = support_shapes[_support_index(location)].element_id
        local.append(_unused_bars(owner, location))
    if any(sec.case.face == "hogging" for sec in designed.sections):
        shared.append(top_bar_assumption(line.line.id))
    sized = _sized_by(covering, len(supports), done)
    out = []
    for b in line.line.beams:
        mine = _locations(line, b.beam_id, covering, xs)
        own = tuple(st for st in (*local, *designed.steps) if _at(st) in mine)
        suggestions: tuple[Suggestion, ...] = tuple(
            s for loc, s in designed.suggestions if loc in mine
        )
        sections = tuple(x for x in designed.summaries if x.location in mine)
        result = DesignResult.from_steps((*shared, *own), suggestions)
        warnings = tuple(text for beam_ids, text in chosen.warnings if b.beam_id in beam_ids)
        spans_of = [s for s, ids in enumerate(covering) if b.beam_id in ids]
        stored = tuple(
            suggestion_data(line, beams, loc, x, sized.get(loc, ()))
            for loc, x in designed.suggestions
            if loc in mine
        )
        diagram = diagram_data(line, spans_of, mine)
        summary = bar_summary(line, b.beam_id, sections)
        out.append(
            BeamDesign(
                b.beam_id, line.line.id, result, sections, warnings, diagram, stored, summary
            )
        )
    return tuple(out)


@dataclass
class _Choices:
    """The engineer's bars and link legs of each beam, mapped to the line's locations. Where
    two beams give different choices for one place (a support between them, a span of two
    beams), the beam whose section designs it wins and both get a warning."""

    line: LineAnalysis
    beams: dict[str, Beam]
    covering: list[list[str]]
    prefix: str
    steps: list[CalcStep] = field(default_factory=list)
    warnings: list[tuple[tuple[str, ...], str]] = field(default_factory=list)

    def resolve(
        self, sagging_shapes: list[Shape], hogging_shapes: list[Shape]
    ) -> tuple[dict[str, BarArrangement], dict[int, int]]:
        bars: dict[str, BarArrangement] = {}
        legs: dict[int, int] = {}
        for s, ids in enumerate(self.covering):
            where = f"span {s + 1} of {self.line.line.id}"
            given = {b: self._bars(b).bottom for b in ids}
            if pick := self._pick(
                given, sagging_shapes[s].element_id, "Bottom bars", where, f"span{s + 1}"
            ):
                bars[f"span{s + 1}"] = pick.arrangement()
            counts = {b: self.beams[b].link_legs for b in ids}
            if n := self._pick(
                counts, sagging_shapes[s].element_id, "Link legs", where, f"span{s + 1}"
            ):
                legs[s] = n
        for i, point in enumerate(self.line.line.supports):
            tops: dict[str, BarChoice | None] = {}
            for b in self.line.line.beams:
                for key, x in (("top_start", b.start_x_mm), ("top_end", b.end_x_mm)):
                    choice = getattr(self._bars(b.beam_id), key)
                    if choice is not None and abs(x - point.x_mm) <= OVERLAP_TOLERANCE_mm:
                        tops[b.beam_id] = choice
            holder = point.holder.element_id if point.holder.kind != "beam" else None
            where = holder or f"support {support_label(i)} of {self.line.line.id}"
            if pick := self._pick(
                tops, hogging_shapes[i].element_id, "Top bars", where, f"support{support_label(i)}"
            ):
                bars[f"support{support_label(i)}"] = pick.arrangement()
        return bars, legs

    def _bars(self, beam_id: str) -> BeamBars:
        return self.beams[beam_id].bars or BeamBars()

    def _pick[T: (BarChoice, int)](
        self, given: dict[str, T | None], designer: str, what: str, where: str, location: str
    ) -> T | None:
        chosen = {b: c for b, c in given.items() if c is not None}
        if not chosen:
            return None
        winner = designer if designer in chosen else next(iter(chosen))
        losers: list[str] = [b for b, c in chosen.items() if c != chosen[winner]]
        if losers:
            text = f"{what} at {where}: {winner}'s {self._text(chosen[winner])} used; " + "; ".join(
                f"{b}'s {self._text(chosen[b])} not used" for b in losers
            )
            self.warnings.append(((winner, *losers), text))
            key = what.lower().replace(" ", "_")
            self.steps.append(
                trace.step(
                    id=f"beam.{winner}.detailing.{location}.{key}_not_used",
                    group="detailing",
                    title=f"Warning: {what.lower()} chosen differently on two beams",
                    clause=DETAILING_ASSUMPTION_CLAUSE,
                    formula=text,
                    template="",
                    values={},
                    value="warning",
                    unit="-",
                )
            )
        return chosen[winner]

    def _text(self, choice: BarChoice | int) -> str:
        if isinstance(choice, int):
            return f"{choice} legs"
        return choice.arrangement().label(self.prefix)


def _support_index(location: str) -> int:
    """ "supportB" → 1 (bottom bars are always used: every span is designed)."""
    label = location.removeprefix("support")
    return next(i for i in range(len(label) * 26 + 26) if support_label(i) == label)


def _unused_bars(beam_id: str, location: str) -> CalcStep:
    return trace.step(
        id=f"beam.{beam_id}.detailing.{location}.top_bars_not_used",
        group="detailing",
        title="Engineer's top bars not used",
        clause=DETAILING_ASSUMPTION_CLAUSE,
        formula="No hogging section here (e.g. a free cantilever tip): the top bars chosen "
        "are not used",
        template="",
        values={},
        value="not used",
        unit="-",
    )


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


def _sized_by(
    covering: list[list[str]], support_count: int, done: set[str]
) -> dict[str, tuple[str, ...]]:
    """The beams whose b and h make each location's section: a span's beams; at a support the
    beams either side (the smaller one is used); a span end takes its support's when a
    hogging section is designed there (its shear uses that section), else its span's."""

    def at_support(i: int) -> tuple[str, ...]:
        return tuple(b for s in (i - 1, i) if 0 <= s < len(covering) for b in covering[s])

    out: dict[str, tuple[str, ...]] = {}
    for s, ids in enumerate(covering):
        out[f"span{s + 1}"] = tuple(ids)
        for end, i in (("left", s), ("right", s + 1)):
            hogging = f"support{support_label(i)}" in done
            out[f"span{s + 1}-{end}"] = at_support(i) if hogging else tuple(ids)
    for i in range(support_count):
        out[f"support{support_label(i)}"] = at_support(i)
    return out


def _at(step: CalcStep) -> str:
    return step.id.split(".")[3]


def _support_shape(
    beams: dict[str, Beam],
    covering: list[list[str]],
    sagging_shapes: list[Shape],
    i: int,
    line_id: str,
    steps: list[CalcStep],
) -> Shape:
    """The smaller beam where the beams either side differ, with the flange of a span next
    to the support (T before L, then the wider): flexure designs it as bw (hogging), but
    the flange is in tension, which sets the minimum steel (BS 8110-1 Table 3.25; EC2 bt)."""
    near = [s for s in (i - 1, i) if 0 <= s < len(covering)]
    flanges = [f for s in near if (f := sagging_shapes[s].flange) is not None]
    flange = max(flanges, key=lambda f: (f.kind == "T", f.bf_mm), default=None)
    sides = [covering[s][0] for s in near]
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
    return Shape(beam.id, beam.b_mm, beam.h_mm, flange)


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
