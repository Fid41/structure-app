"""Quick beam: analyse and design one continuous beam to BS 8110 or EC2 (spec 05 step 1,
unit 2.7; both codes spec 07 step 4).

Orchestration only; every formula lives in `analysis/` or `codes/`. Code-agnostic: the
beam's `code_inputs` (`design/quick_beam_codes.py`) supplies the materials, detailing inputs,
design functions and support conditions of its code. Units: N, mm.

Sections, effective depth (recomputed with the chosen bars) and shear: `design/beam_sections.py`,
shared with the building beams (spec 18).

`tension_bars` gives the engineer's arrangement for a section by location ("span1",
"supportB"); other sections choose bars automatically. Suggestion fields are renamed to the
request fields: "tension_bars" → "tension_bars.<location>", "links.legs" → "link_legs".

EC2 crack control needs the quasi-permanent load ratio (Gk + ψ2 Qk)/(γG Gk + γQ Qk): one
per span from its characteristic totals (self-weight included), a support section taking
the larger of its two spans (founder, 2026-11-15).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from engine.analysis.beam_model import BeamModel, DistributedLoad, LoadCase, PointLoad, SupportType
from engine.analysis.calc_steps import analysis_steps
from engine.analysis.patterns import PatternResult, analyse_patterns
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.codes.base import DesignCode
from engine.design.beam_geometry import Flange, gross_area_mm2
from engine.design.beam_sections import (
    DETAILING_ASSUMPTION_CLAUSE,
    GEOMETRY_CLAUSE,
    DesignedSection,
    Detailing,
    LineSections,
    SectionSummary,
    Shape,
    design_sections,
    section_of,
    top_bar_assumption,
)
from engine.design.errors import DesignInputError
from engine.design.quick_beam_codes import (
    QuickBeamCode,
    quasi_permanent_ratio,
)
from engine.design.suggestions import (
    BeamLoading,
    SpanEnd,
)
from engine.detailing.bars import DEFAULT_BAR_MARK, DEFAULT_MIN_MAIN_BAR_MM, BarArrangement, BarMark
from engine.units import kn_per_m_to_n_per_mm, mm_to_m

# Any positive constant: moments, shears and reactions of a constant-EI beam do not depend
# on its value, and deflections are not reported.
RELATIVE_EI_N_MM2 = 1.0e12
SELF_WEIGHT_CLAUSE = "Dead load: beam self-weight (unit weight γ as input)"  # VERIFY: source


@dataclass(frozen=True)
class QuickPointLoad:
    span_index: int
    position_mm: float
    dead_N: float
    imposed_N: float


@dataclass(frozen=True)
class QuickBeamInput:
    """One beam, uniform section, characteristic loads (self-weight added if asked)."""

    element_id: str
    spans_mm: tuple[float, ...]
    supports: tuple[SupportType, ...]
    b_mm: float
    h_mm: float
    flange: Flange | None
    cover_mm: float
    link_diameter_mm: float
    link_legs: int
    aggregate_mm: float
    main_bar_diameter_mm: float
    dead_udl_N_per_mm: tuple[float, ...]
    imposed_udl_N_per_mm: tuple[float, ...]
    point_loads: tuple[QuickPointLoad, ...]
    include_self_weight: bool
    concrete_unit_weight_kN_per_m3: float
    code: DesignCode
    # The code's materials and settings (`BS8110BeamInputs` or `EC2BeamInputs`).
    code_inputs: QuickBeamCode
    tension_bars: Mapping[str, BarArrangement] = field(default_factory=dict)
    # Bar selection never picks a smaller main bar (founder setting, default Y12).
    min_main_bar_mm: float = DEFAULT_MIN_MAIN_BAR_MM
    # High-yield bar label letter (founder setting, both codes).
    bar_mark: BarMark = DEFAULT_BAR_MARK

    @property
    def bar_prefix(self) -> str:
        """Label letter of this beam's main bars ("R" for BS 8110 mild steel)."""
        return self.code_inputs.section_materials().bar_prefix(self.bar_mark)


@dataclass(frozen=True)
class QuickBeamResult:
    design: DesignResult
    analysis: PatternResult
    sections: tuple[SectionSummary, ...]


def design_quick_beam(beam: QuickBeamInput) -> QuickBeamResult:
    """Analyse the beam for every load arrangement of the code, then design its sections."""
    _validate(beam)
    model = BeamModel(beam.spans_mm, beam.supports, RELATIVE_EI_N_MM2)
    dead, imposed, weight_step = _load_cases(beam, model)
    result = analyse_patterns(model, dead, imposed, beam.code)
    steps: list[CalcStep] = [
        weight_step,
        *analysis_steps(beam.element_id, model, dead, imposed, result, beam.code),
    ]
    ratios = _quasi_permanent_ratios(beam, dead, imposed, steps)
    gamma = beam.concrete_unit_weight_kN_per_m3

    def loading(span_index: int, end: SpanEnd | None) -> BeamLoading | None:
        # Size suggestions are re-analysed with the added self-weight only when the
        # self-weight is part of the dead load.
        if not beam.include_self_weight:
            return None
        return BeamLoading(model, dead, imposed, gamma, span_index, end)

    shape = _shape(beam)
    count = len(beam.spans_mm)
    designed = design_sections(
        LineSections(
            code=beam.code,
            code_inputs=beam.code_inputs,
            spans_mm=beam.spans_mm,
            supports=beam.supports,
            result=result,
            detailing=_detailing(beam),
            span_shapes=(shape,) * count,
            support_shapes=(shape,) * (count + 1),
            ratios=ratios,
            loading=loading,
            tension_bars=beam.tension_bars,
        )
    )
    _check_given_bars(beam, designed.sections)
    if any(sec.case.face == "hogging" for sec in designed.sections):
        steps.append(top_bar_assumption(beam.element_id))
    steps.extend(designed.steps)
    suggestions = [_request_field(s, location) for location, s in designed.suggestions]
    summaries = designed.summaries
    return QuickBeamResult(
        DesignResult.from_steps(tuple(steps), tuple(suggestions)), result, tuple(summaries)
    )


def _quasi_permanent_ratios(
    beam: QuickBeamInput, dead: LoadCase, imposed: LoadCase, steps: list[CalcStep]
) -> tuple[float, ...] | None:
    """One quasi-permanent load ratio per span (with its step), for codes that use it."""
    if not beam.code_inputs.uses_quasi_permanent_ratio:
        return None
    ratios: list[float] = []
    for s in range(len(beam.spans_mm)):
        ratio, step = quasi_permanent_ratio(
            beam.code, beam.element_id, s, _span_total_N(dead, s), _span_total_N(imposed, s)
        )
        ratios.append(ratio)
        steps.append(step)
    return tuple(ratios)


def _span_total_N(case: LoadCase, span_index: int) -> float:
    """Total characteristic load on one span (UDLs over their length, point loads)."""
    total = 0.0
    for load in case.loads:
        if load.span_index != span_index:
            continue
        if isinstance(load, PointLoad):
            total += load.force_N
        else:
            length = load.end_mm - load.start_mm
            total += length * (load.load_start_N_per_mm + load.load_end_N_per_mm) / 2
    return total


def _shape(beam: QuickBeamInput) -> Shape:
    return Shape(beam.element_id, beam.b_mm, beam.h_mm, beam.flange)


def _detailing(beam: QuickBeamInput) -> Detailing:
    return Detailing(
        beam.cover_mm,
        beam.link_diameter_mm,
        beam.link_legs,
        beam.aggregate_mm,
        beam.main_bar_diameter_mm,
        beam.min_main_bar_mm,
        beam.bar_mark,
    )


def _check_given_bars(beam: QuickBeamInput, designed: tuple[DesignedSection, ...]) -> None:
    locations = [sec.location for sec in designed]
    unknown = sorted(set(beam.tension_bars) - set(locations))
    if unknown:
        raise DesignInputError(
            f"tension_bars given for sections that are not designed: {', '.join(unknown)}"
            f" (designed: {', '.join(locations) or 'none'})"
        )


def _request_field(suggestion: Suggestion, location: str) -> Suggestion:
    """Rename a suggestion's field to the quick beam request field it fills."""
    names = {"tension_bars": f"tension_bars.{location}", "links.legs": "link_legs"}
    name = names.get(suggestion.field)
    return suggestion if name is None else replace(suggestion, field=name)


def _validate(beam: QuickBeamInput) -> None:
    count = len(beam.spans_mm)
    if len(beam.dead_udl_N_per_mm) != count or len(beam.imposed_udl_N_per_mm) != count:
        raise DesignInputError(f"dead and imposed UDLs need one value per span ({count})")
    if any(w < 0 for w in (*beam.dead_udl_N_per_mm, *beam.imposed_udl_N_per_mm)):
        raise DesignInputError("UDLs must be ≥ 0 (downward)")
    if beam.concrete_unit_weight_kN_per_m3 <= 0:
        raise DesignInputError("concrete_unit_weight_kN_per_m3 must be > 0")
    if beam.main_bar_diameter_mm <= 0:
        raise DesignInputError("main_bar_diameter_mm must be > 0")


def _load_cases(beam: QuickBeamInput, model: BeamModel) -> tuple[LoadCase, LoadCase, CalcStep]:
    prefix = f"beam.{beam.element_id}.analysis"
    main = beam.main_bar_diameter_mm
    section = section_of(_shape(beam), _detailing(beam), main, main)
    if beam.include_self_weight:
        w_kN_per_m = mm_to_m(mm_to_m(gross_area_mm2(section))) * beam.concrete_unit_weight_kN_per_m3
        values = {
            "b": mm_to_m(beam.b_mm),
            "h": mm_to_m(beam.h_mm),
            "g": beam.concrete_unit_weight_kN_per_m3,
        }
        if beam.flange is None:
            formula, template = "w_sw = b × h × γ", "w_sw = {b} × {h} × {g}"
        else:
            values |= {"bf": mm_to_m(beam.flange.bf_mm), "hf": mm_to_m(beam.flange.hf_mm)}
            formula = "w_sw = (b × h + (bf - b) × hf) × γ"
            template = "w_sw = ({b} × {h} + ({bf} - {b}) × {hf}) × {g}"
        weight_step = trace.step(
            id=f"{prefix}.self_weight",
            group="analysis",
            title="Self-weight (added to dead load on every span)",
            clause=SELF_WEIGHT_CLAUSE,
            formula=formula,
            template=template,
            values=values,
            value=w_kN_per_m,
            unit="kN/m",
        )
        own = kn_per_m_to_n_per_mm(w_kN_per_m)
    else:
        weight_step = trace.step(
            id=f"{prefix}.self_weight",
            group="analysis",
            title="Self-weight",
            clause=SELF_WEIGHT_CLAUSE,
            formula="Self-weight not added: the dead UDL as entered includes it",
            template="",
            values={},
            value="not added",
            unit="-",
        )
        own = 0.0
    dead: list[DistributedLoad | PointLoad] = []
    imposed: list[DistributedLoad | PointLoad] = []
    for s in range(model.span_count):
        for w in (beam.dead_udl_N_per_mm[s], own):
            if w > 0:
                dead.append(model.udl(s, w))
        if beam.imposed_udl_N_per_mm[s] > 0:
            imposed.append(model.udl(s, beam.imposed_udl_N_per_mm[s]))
    for p in beam.point_loads:
        dead.append(PointLoad(p.span_index, p.position_mm, p.dead_N))
        imposed.append(PointLoad(p.span_index, p.position_mm, p.imposed_N))
    return LoadCase("dead", tuple(dead)), LoadCase("imposed", tuple(imposed)), weight_step


__all__ = [
    "DETAILING_ASSUMPTION_CLAUSE",
    "GEOMETRY_CLAUSE",
    "QuickBeamInput",
    "QuickBeamResult",
    "QuickPointLoad",
    "SectionSummary",
    "design_quick_beam",
]
