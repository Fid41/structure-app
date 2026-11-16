"""Quick beam: analyse and design one continuous beam to BS 8110 or EC2 (spec 05 step 1,
unit 2.7; both codes spec 07 step 4).

Orchestration only; every formula lives in `analysis/` or `codes/`. Code-agnostic: the
beam's `code_inputs` (`design/quick_beam_codes.py`) supplies the materials, detailing inputs,
design functions and support conditions of its code. Units: N, mm.

Sections designed:
- sagging: each span at its peak sagging moment (stations and critical points); a span
  that never sags gets a nominal bottom section designed at M = 0, so As,req = As,min and
  bars are selected as usual (founder, Milestone A review 2026-11-15);
- hogging: each support with a hogging moment;
- shear: each span end at a support, at the support centreline (no enhancement, no
  face-of-support reduction: conservative).

Effective depth: d = h - c - φlink - φ/2 and d' = c + φlink + φ'/2, first with the assumed
main bar size. If the bars chosen differ, d and d' are recomputed with the chosen sizes and
the section redesigned (at most `MAX_DEPTH_PASSES` passes). This keeps the calculation
consistent with the bars; it never changes the member size. A last step checks that the
bar size used for d equals the bar size chosen.

Shear uses the tension bars at that end: the hogging bars where the support has a hogging
section, otherwise the span's sagging bars (assumed to continue d beyond the section until
curtailment exists, spec 18).

`tension_bars` gives the engineer's arrangement for a section by location ("span1",
"supportB"); other sections choose bars automatically. Suggestion fields are renamed to the
request fields: "tension_bars" → "tension_bars.<location>", "links.legs" → "link_legs".

EC2 crack control needs the quasi-permanent load ratio (Gk + ψ2 Qk)/(γG Gk + γQ Qk): one
per span from its characteristic totals (self-weight included), a support section taking
the larger of its two spans (founder, 2026-11-15).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from engine.analysis.beam_model import BeamModel, DistributedLoad, LoadCase, PointLoad, SupportType
from engine.analysis.calc_steps import analysis_steps, support_label
from engine.analysis.patterns import PatternResult, analyse_patterns
from engine.analysis.peaks import ZERO_RATIO
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.calc_trace.types import ResultStatus
from engine.codes.base import DesignCode
from engine.design.beam_geometry import BeamSection, Face, Flange, Links, gross_area_mm2
from engine.design.errors import DesignInputError
from engine.design.quick_beam_codes import (
    QuickBeamCode,
    SectionDesignLike,
    ShearResultLike,
    quasi_permanent_ratio,
)
from engine.design.suggestions import (
    BeamLoading,
    SectionCase,
    ShearCase,
    SpanEnd,
    suggest_section_fixes,
    suggest_shear_fixes,
)
from engine.detailing.bars import DEFAULT_BAR_MARK, DEFAULT_MIN_MAIN_BAR_MM, BarArrangement, BarMark
from engine.units import kn_per_m_to_n_per_mm, mm_to_m

MAX_DEPTH_PASSES = 3
# Any positive constant: moments, shears and reactions of a constant-EI beam do not depend
# on its value, and deflections are not reported.
RELATIVE_EI_N_MM2 = 1.0e12
GEOMETRY_GROUP = "geometry"
DETAILING_ASSUMPTION_CLAUSE = "Detailing assumption"
GEOMETRY_CLAUSE = "Section geometry (definition of d and d')"  # VERIFY: clause to cite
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
class SectionSummary:
    """One designed section. `design_value` is |M| (N·mm) or |V| (N); `reinforcement` is
    e.g. "3Y20" or "Y10 2 legs @ 300", "" when none was found."""

    location: str
    kind: Literal["sagging", "hogging", "shear"]
    design_value: float
    d_mm: float
    reinforcement: str
    status: ResultStatus
    # A span that never sags: bottom bars for As,min only ("Span n (bottom, nominal)").
    nominal: bool = False


@dataclass(frozen=True)
class QuickBeamResult:
    design: DesignResult
    analysis: PatternResult
    sections: tuple[SectionSummary, ...]


@dataclass(frozen=True)
class _Section:
    location: str
    design: SectionDesignLike
    section: BeamSection
    case: SectionCase
    geometry: tuple[CalcStep, ...]
    nominal: bool = False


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

    scale = max(abs(m) for env in result.spans for m in (*env.moment_max_Nmm, *env.moment_min_Nmm))
    sagging: dict[int, _Section] = {}
    hogging: dict[int, _Section] = {}
    for s, env in enumerate(result.spans):
        candidates = [
            *zip(env.moment_max_Nmm, env.moment_max_case, strict=True),
            *((p.moment_max_Nmm, p.moment_max_case) for p in env.critical_points),
        ]
        peak, peak_case = max(candidates, key=lambda c: c[0])  # ties keep the first
        sags = peak > ZERO_RATIO * scale
        designed = _design(
            beam,
            f"span{s + 1}",
            "sagging",
            beam.code_inputs.span_support(beam.supports, s),
            beam.spans_mm[s],
            peak if sags else 0.0,
            loading(s, None) if sags else None,
            peak_case if sags else "",
            None if ratios is None else ratios[s],
        )
        sagging[s] = designed if sags else replace(designed, nominal=True)
    for i in range(len(beam.supports)):
        moment, span, end, hog_case = _support_moment(result, i)
        if moment < -ZERO_RATIO * scale:
            support, span_mm = beam.code_inputs.hogging_support(beam.supports, beam.spans_mm, i)
            adjacent = [s for s in (i - 1, i) if 0 <= s < len(beam.spans_mm)]
            hogging[i] = _design(
                beam,
                f"support{support_label(i)}",
                "hogging",
                support,
                span_mm,
                -moment,
                loading(span, end),
                hog_case,
                None if ratios is None else max(ratios[s] for s in adjacent),
            )
    if hogging:
        steps.append(_top_bar_assumption(beam.element_id))
    _check_given_bars(beam, (*sagging.values(), *hogging.values()))
    suggestions: list[Suggestion] = []
    summaries: list[SectionSummary] = []
    for sec in (*sagging.values(), *hogging.values()):
        if sec.nominal:
            steps.append(_nominal_step(beam.element_id, sec.location))
        steps.extend((*sec.geometry, *sec.design.steps))
        suggestions.extend(_request_field(s, sec.location) for s in suggest_section_fixes(sec.case))
        summaries.append(_section_summary(sec))
    for s in range(model.span_count):
        for end, i in (("left", s), ("right", s + 1)):
            if beam.supports[i] is SupportType.FREE:
                continue
            k = 0 if end == "left" else -1
            env = result.spans[s]
            shear = max(abs(env.shear_max_N[k]), abs(env.shear_min_N[k]))
            location = f"span{s + 1}-{end}"
            source = hogging.get(i) or sagging.get(s)
            area = _tension_area(source)
            if source is None or area is None:
                steps.append(_no_shear_step(beam.element_id, location))
                continue
            designer = beam.code_inputs.shear_designer()
            case = ShearCase(
                element_id=beam.element_id,
                location=location,
                section=source.section,
                materials=beam.code_inputs.shear_materials(),
                links=Links(beam.link_diameter_mm, beam.link_legs, beam.cover_mm),
                shear_N=shear,
                as_provided_mm2=area,
                code=beam.code,
                design=designer,
                loading=loading(s, end),
            )
            shear_result = designer(case)
            steps.extend(shear_result.steps)
            suggestions.extend(_request_field(s, location) for s in suggest_shear_fixes(case))
            summaries.append(_shear_summary(beam, location, shear, case, shear_result))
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


def _check_given_bars(beam: QuickBeamInput, designed: tuple[_Section, ...]) -> None:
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
    section = _section(beam, beam.main_bar_diameter_mm, beam.main_bar_diameter_mm)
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


def _section(beam: QuickBeamInput, tension_mm: float, compression_mm: float) -> BeamSection:
    to_bars = beam.cover_mm + beam.link_diameter_mm
    return BeamSection(
        b_mm=beam.b_mm,
        h_mm=beam.h_mm,
        d_mm=beam.h_mm - to_bars - tension_mm / 2,
        d2_mm=to_bars + compression_mm / 2,
        flange=beam.flange,
    )


def _support_moment(result: PatternResult, i: int) -> tuple[float, int, SpanEnd, str]:
    """Most hogging envelope moment at support i, with the span end it is read from and the
    governing arrangement."""
    ends: list[tuple[float, int, SpanEnd, str]] = []
    if i > 0:
        left = result.spans[i - 1]
        ends.append((left.moment_min_Nmm[-1], i - 1, "right", left.moment_min_case[-1]))
    if i < len(result.spans):
        right = result.spans[i]
        ends.append((right.moment_min_Nmm[0], i, "left", right.moment_min_case[0]))
    return min(ends, key=lambda e: e[0])


def _design(
    beam: QuickBeamInput,
    location: str,
    face: Face,
    support: str,
    span_mm: float,
    moment_Nmm: float,
    loading: BeamLoading | None,
    governing_case: str,
    ratio: float | None,
) -> _Section:
    used = (beam.main_bar_diameter_mm, beam.main_bar_diameter_mm)
    codes = beam.code_inputs
    materials = codes.section_materials()
    inputs = codes.detailing_inputs(
        beam.cover_mm,
        beam.link_diameter_mm,
        beam.aggregate_mm,
        beam.min_main_bar_mm,
        beam.bar_mark,
    )
    designer = codes.section_designer(ratio)
    given = beam.tension_bars.get(location)
    for n in range(MAX_DEPTH_PASSES):
        section = _section(beam, *used)
        case = SectionCase(
            beam.element_id,
            location,
            face,
            support,
            span_mm,
            section,
            materials,
            inputs,
            moment_Nmm,
            beam.code,
            designer,
            tension_bars=given,
            loading=loading,
            governing_case=governing_case,
        )
        design = designer(case)
        chosen = _chosen_sizes(design, *used)
        if chosen == used or n == MAX_DEPTH_PASSES - 1:
            break
        used = chosen
    geometry = _geometry_steps(beam, location, section, used, design)
    return _Section(location, design, section, case, geometry)


def _chosen_sizes(
    design: SectionDesignLike, tension_mm: float, compression_mm: float
) -> tuple[float, float]:
    detailing = design.detailing
    if detailing is None:
        return tension_mm, compression_mm
    t = detailing.tension_bars.diameter_mm if detailing.tension_bars else tension_mm
    c = detailing.compression_bars.diameter_mm if detailing.compression_bars else compression_mm
    return t, c


def _geometry_steps(
    beam: QuickBeamInput,
    location: str,
    section: BeamSection,
    used: tuple[float, float],
    design: SectionDesignLike,
) -> tuple[CalcStep, ...]:
    """d, d' and the check that the tension bar size used for d is the size chosen.
    `section` and `used` are the last pass's."""
    prefix = f"beam.{beam.element_id}.{GEOMETRY_GROUP}.{location}"
    used_mm, used_c_mm = used
    common = {"c": beam.cover_mm, "l": beam.link_diameter_mm}
    steps = [
        trace.step(
            id=f"{prefix}.d",
            group=GEOMETRY_GROUP,
            title="Effective depth d",
            clause=GEOMETRY_CLAUSE,
            formula="d = h - c - φlink - φ/2",
            template="d = {h} - {c} - {l} - {p}/2",
            values={"h": beam.h_mm, **common, "p": used_mm},
            value=section.d_mm,
            unit="mm",
        ),
        trace.step(
            id=f"{prefix}.d2",
            group=GEOMETRY_GROUP,
            title="Depth to compression steel d'",
            clause=GEOMETRY_CLAUSE,
            formula="d' = c + φlink + φ'/2",
            template="d' = {c} + {l} + {p}/2",
            values={**common, "p": used_c_mm},
            value=section.d2_mm,
            unit="mm",
        ),
    ]
    detailing = design.detailing
    if detailing is not None and detailing.tension_bars is not None:
        steps.append(
            trace.step(
                id=f"{prefix}.bar_size",
                group=GEOMETRY_GROUP,
                title="Bar size used for d = bar size chosen",
                clause=GEOMETRY_CLAUSE,
                formula="φ (in d) = φ (bars chosen)",
                template="φ = {p}",
                values={"p": used_mm},
                value=detailing.tension_bars.diameter_mm,
                unit="mm",
                limit=used_mm,
                comparator="==",
            )
        )
    return tuple(steps)


def _tension_area(source: _Section | None) -> float | None:
    if source is None or source.design.detailing is None:
        return None
    detailing = source.design.detailing
    return detailing.as_prov_mm2 if detailing.tension_bars else detailing.as_design_mm2


def _no_shear_step(element_id: str, location: str) -> CalcStep:
    return trace.step(
        id=f"beam.{element_id}.shear.{location}.not_designed",
        group="shear",
        title="Shear not designed",
        clause="n/a",
        formula="No tension steel at this end (flexure failed): fix flexure first",
        template="",
        values={},
        value="not designed",
        unit="-",
    )


def _nominal_step(element_id: str, location: str) -> CalcStep:
    """Why a span with no sagging moment still gets bottom bars."""
    return trace.step(
        id=f"beam.{element_id}.flexure.{location}.nominal",
        group="flexure",
        title="Nominal bottom reinforcement",
        clause=DETAILING_ASSUMPTION_CLAUSE,
        formula=(
            "No load arrangement gives a sagging moment in this span: bottom bars designed "
            "for M = 0, so As,req = As,min"
        ),
        template="",
        values={},
        value="nominal",
        unit="-",
    )


def _top_bar_assumption(element_id: str) -> CalcStep:
    """Detailing assumption printed with the analysis assumptions (curtailment: spec 25)."""
    return trace.step(
        id=f"beam.{element_id}.analysis.assumption.top_bars",
        group="analysis",
        title="Top bars over supports",
        clause=DETAILING_ASSUMPTION_CLAUSE,
        formula=(
            "Top bars over supports assumed continuous across any span with hogging; "
            "curtailment not yet considered"
        ),
        template="",
        values={},
        value="continuous",
        unit="-",
    )


def _section_summary(sec: _Section) -> SectionSummary:
    detailing = sec.design.detailing
    bars = detailing.tension_bars if detailing else None
    prefix = sec.case.materials.bar_prefix(sec.case.inputs.bar_mark)
    return SectionSummary(
        sec.location,
        sec.case.face,
        sec.case.moment_Nmm,
        sec.section.d_mm,
        bars.label(prefix) if bars else "",
        sec.design.status,
        sec.nominal,
    )


def _shear_summary(
    beam: QuickBeamInput, location: str, shear_N: float, case: ShearCase, result: ShearResultLike
) -> SectionSummary:
    spacing = beam.code_inputs.link_spacing_mm(result)
    links = case.links
    text = "" if not spacing else f"φ{links.diameter_mm:g} {links.legs} legs @ {spacing:.0f}"
    return SectionSummary(location, "shear", shear_N, case.section.d_mm, text, result.status)


__all__ = [
    "QuickBeamInput",
    "QuickBeamResult",
    "QuickPointLoad",
    "SectionSummary",
    "design_quick_beam",
]
