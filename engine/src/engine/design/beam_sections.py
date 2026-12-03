"""Section design of one continuous beam from its pattern envelopes (moved out of the quick
beam for spec 18: the quick beam and the building beams share it). Orchestration only; every
formula lives in `analysis/` or `codes/`. Units: N, mm.

Sections designed:
- sagging: each span at its peak sagging moment (stations and critical points); a span
  that never sags gets a nominal bottom section designed at M = 0, so As,req = As,min and
  bars are selected as usual (founder, Milestone A review 2026-11-15);
- hogging: each support with a hogging moment;
- shear: each span end at a support, at the support centreline (no enhancement, no
  face-of-support reduction: conservative).

Each section has its own shape (b, h, flange) and element id, so a beam line of several
beams designs each span with its own beam. Effective depth: d = h - c - φlink - φ/2 and
d' = c + φlink + φ'/2, first with the assumed main bar size. If the bars chosen differ, d and
d' are recomputed with the chosen sizes and the section redesigned (at most
`MAX_DEPTH_PASSES` passes). A last step checks that the bar size used for d equals the bar
size chosen. Bars are one layer of one size (v1).

Shear uses the tension bars at that end: the hogging bars where the support has a hogging
section, otherwise the span's sagging bars (assumed to continue d beyond the section until
curtailment exists).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from engine.analysis.beam_model import SupportType
from engine.analysis.calc_steps import support_label
from engine.analysis.patterns import PatternResult
from engine.analysis.peaks import ZERO_RATIO
from engine.calc_trace import CalcStep, Suggestion, trace
from engine.calc_trace.types import ResultStatus
from engine.codes.base import DesignCode
from engine.design.beam_geometry import BeamSection, Face, Flange, Links
from engine.design.quick_beam_codes import QuickBeamCode, SectionDesignLike, ShearResultLike
from engine.design.suggestions import (
    BeamLoading,
    SectionCase,
    ShearCase,
    SpanEnd,
    suggest_section_fixes,
    suggest_shear_fixes,
)
from engine.detailing.bars import BAR_DIAMETERS_MM, DEFAULT_LAYER_GAP_MM, BarArrangement, BarMark

MAX_DEPTH_PASSES = 3
GEOMETRY_GROUP = "geometry"
DETAILING_ASSUMPTION_CLAUSE = "Detailing assumption"
GEOMETRY_CLAUSE = "Section geometry (definition of d and d')"  # VERIFY: clause to cite


@dataclass(frozen=True)
class Shape:
    """The section designed at one location, and the element it belongs to."""

    element_id: str
    b_mm: float
    h_mm: float
    flange: Flange | None
    link_legs: int | None = None  # the engineer's legs for shear in this span (spec 18)


@dataclass(frozen=True)
class Detailing:
    cover_mm: float
    link_diameter_mm: float
    link_legs: int
    aggregate_mm: float
    main_bar_diameter_mm: float  # assumed first, for d
    min_main_bar_mm: float
    bar_mark: BarMark
    max_main_bar_mm: float = BAR_DIAMETERS_MM[-1]
    layer_gap_mm: float = DEFAULT_LAYER_GAP_MM


# The tension steel d is worked out for: the assumed bar size first, then the bars chosen.
Tension = float | BarArrangement


@dataclass(frozen=True)
class LineSections:
    """One continuous beam: its spans, supports, envelopes and the shape at each location."""

    code: DesignCode
    code_inputs: QuickBeamCode
    spans_mm: tuple[float, ...]
    supports: tuple[SupportType, ...]
    result: PatternResult
    detailing: Detailing
    span_shapes: tuple[Shape, ...]  # sagging section of each span
    support_shapes: tuple[Shape, ...]  # hogging section at each support
    ratios: tuple[float, ...] | None  # quasi-permanent ratio per span (EC2)
    loading: Callable[[int, SpanEnd | None], BeamLoading | None]
    tension_bars: Mapping[str, BarArrangement]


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
    element_id: str = ""


@dataclass(frozen=True)
class DesignedSection:
    location: str
    design: SectionDesignLike
    section: BeamSection
    case: SectionCase
    geometry: tuple[CalcStep, ...]
    nominal: bool = False


@dataclass(frozen=True)
class LineDesign:
    steps: tuple[CalcStep, ...]
    suggestions: tuple[tuple[str, Suggestion], ...]  # (location, suggestion)
    summaries: tuple[SectionSummary, ...]
    sections: tuple[DesignedSection, ...]


def design_sections(line: LineSections) -> LineDesign:
    """Design the sagging, hogging and shear sections of one continuous beam."""
    result = line.result
    scale = max(abs(m) for env in result.spans for m in (*env.moment_max_Nmm, *env.moment_min_Nmm))
    sagging: dict[int, DesignedSection] = {}
    hogging: dict[int, DesignedSection] = {}
    for s, env in enumerate(result.spans):
        candidates = [
            *zip(env.moment_max_Nmm, env.moment_max_case, strict=True),
            *((p.moment_max_Nmm, p.moment_max_case) for p in env.critical_points),
        ]
        peak, peak_case = max(candidates, key=lambda c: c[0])  # ties keep the first
        sags = peak > ZERO_RATIO * scale
        designed = _design(
            line,
            line.span_shapes[s],
            f"span{s + 1}",
            "sagging",
            line.code_inputs.span_support(line.supports, s),
            line.spans_mm[s],
            peak if sags else 0.0,
            line.loading(s, None) if sags else None,
            peak_case if sags else "",
            None if line.ratios is None else line.ratios[s],
        )
        sagging[s] = designed if sags else replace(designed, nominal=True)
    for i in range(len(line.supports)):
        moment, span, end, hog_case = support_moment(result, i)
        if moment < -ZERO_RATIO * scale:
            support, span_mm = line.code_inputs.hogging_support(line.supports, line.spans_mm, i)
            adjacent = [s for s in (i - 1, i) if 0 <= s < len(line.spans_mm)]
            hogging[i] = _design(
                line,
                line.support_shapes[i],
                f"support{support_label(i)}",
                "hogging",
                support,
                span_mm,
                -moment,
                line.loading(span, end),
                hog_case,
                None if line.ratios is None else max(line.ratios[s] for s in adjacent),
            )
    steps: list[CalcStep] = []
    suggestions: list[tuple[str, Suggestion]] = []
    summaries: list[SectionSummary] = []
    designed_all = (*sagging.values(), *hogging.values())
    for sec in designed_all:
        if sec.nominal:
            steps.append(_nominal_step(sec.case.element_id, sec.location))
        steps.extend((*sec.geometry, *sec.design.steps))
        suggestions.extend((sec.location, s) for s in suggest_section_fixes(sec.case))
        summaries.append(_section_summary(sec))
    for s in range(len(line.spans_mm)):
        for end, i in (("left", s), ("right", s + 1)):
            if line.supports[i] is SupportType.FREE:
                continue
            k = 0 if end == "left" else -1
            env = result.spans[s]
            shear = max(abs(env.shear_max_N[k]), abs(env.shear_min_N[k]))
            location = f"span{s + 1}-{end}"
            element_id = line.span_shapes[s].element_id
            source = hogging.get(i) or sagging.get(s)
            area = _tension_area(source)
            if source is None or area is None:
                steps.append(_no_shear_step(element_id, location))
                continue
            designer = line.code_inputs.shear_designer()
            d = line.detailing
            case = ShearCase(
                element_id=element_id,
                location=location,
                section=source.section,
                materials=line.code_inputs.shear_materials(),
                links=Links(
                    d.link_diameter_mm, line.span_shapes[s].link_legs or d.link_legs, d.cover_mm
                ),
                shear_N=shear,
                as_provided_mm2=area,
                code=line.code,
                design=designer,
                loading=line.loading(s, end),
            )
            shear_result = designer(case)
            steps.extend(shear_result.steps)
            suggestions.extend((location, s) for s in suggest_shear_fixes(case))
            summaries.append(_shear_summary(line, element_id, location, shear, case, shear_result))
    return LineDesign(tuple(steps), tuple(suggestions), tuple(summaries), designed_all)


def section_of(
    shape: Shape, rules: Detailing, tension: Tension, compression_mm: float
) -> BeamSection:
    """d to the centroid of the tension steel (a bar size, or the bars chosen), d' to the
    compression bars (one layer)."""
    to_bars = rules.cover_mm + rules.link_diameter_mm
    return BeamSection(
        b_mm=shape.b_mm,
        h_mm=shape.h_mm,
        d_mm=shape.h_mm - steel_depth(rules, tension),
        d2_mm=to_bars + compression_mm / 2,
        flange=shape.flange,
    )


def steel_depth(rules: Detailing, tension: Tension) -> float:
    """Depth of the tension steel centroid from the tension face."""
    to_bars = rules.cover_mm + rules.link_diameter_mm
    if isinstance(tension, BarArrangement):
        return tension.centroid_mm(to_bars, rules.layer_gap_mm)
    return to_bars + tension / 2


def support_moment(result: PatternResult, i: int) -> tuple[float, int, SpanEnd, str]:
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
    line: LineSections,
    shape: Shape,
    location: str,
    face: Face,
    support: str,
    span_mm: float,
    moment_Nmm: float,
    loading: BeamLoading | None,
    governing_case: str,
    ratio: float | None,
) -> DesignedSection:
    d = line.detailing
    used: tuple[Tension, float] = (d.main_bar_diameter_mm, d.main_bar_diameter_mm)
    codes = line.code_inputs
    materials = codes.section_materials()
    inputs = codes.detailing_inputs(
        d.cover_mm,
        d.link_diameter_mm,
        d.aggregate_mm,
        d.min_main_bar_mm,
        d.bar_mark,
        d.max_main_bar_mm,
        d.layer_gap_mm,
    )
    designer = codes.section_designer(ratio)
    given = line.tension_bars.get(location)
    for n in range(MAX_DEPTH_PASSES):
        section = section_of(shape, d, *used)
        case = SectionCase(
            shape.element_id,
            location,
            face,
            support,
            span_mm,
            section,
            materials,
            inputs,
            moment_Nmm,
            line.code,
            designer,
            tension_bars=given,
            loading=loading,
            governing_case=governing_case,
        )
        design = designer(case)
        chosen = _chosen(design, *used)
        if _same(d, chosen, used) or n == MAX_DEPTH_PASSES - 1:
            break
        used = chosen
    geometry = _geometry_steps(shape, d, location, section, used, design)
    return DesignedSection(location, design, section, case, geometry)


def _chosen(
    design: SectionDesignLike, tension: Tension, compression_mm: float
) -> tuple[Tension, float]:
    detailing = design.detailing
    if detailing is None:
        return tension, compression_mm
    t = detailing.tension_bars or tension
    c = detailing.compression_bars.diameter_mm if detailing.compression_bars else compression_mm
    return t, c


def _same(rules: Detailing, chosen: tuple[Tension, float], used: tuple[Tension, float]) -> bool:
    same_tension = steel_depth(rules, chosen[0]) == steel_depth(rules, used[0])
    return same_tension and chosen[1] == used[1]


def _simple_size(tension: Tension) -> float | None:
    """The bar size of one layer of one size (or the assumed size), else None."""
    if isinstance(tension, BarArrangement):
        return tension.diameter_mm if tension.is_simple else None
    return tension


def _geometry_steps(
    shape: Shape,
    rules: Detailing,
    location: str,
    section: BeamSection,
    used: tuple[Tension, float],
    design: SectionDesignLike,
) -> tuple[CalcStep, ...]:
    """d, d' and the check that the tension steel used for d is the steel chosen.
    `section` and `used` are the last pass's."""
    prefix = f"beam.{shape.element_id}.{GEOMETRY_GROUP}.{location}"
    used_t, used_c_mm = used
    used_mm = _simple_size(used_t)
    common = {"c": rules.cover_mm, "l": rules.link_diameter_mm}
    if used_mm is not None:
        formula, template = "d = h - c - φlink - φ/2", "d = {h} - {c} - {l} - {p}/2"
        values = {"h": shape.h_mm, **common, "p": used_mm}
    else:
        formula = (
            "d = h - ȳ, ȳ = Σ A y / Σ A: centroid of the tension bars from the face, each bar "
            "on the links, a second layer at the layer gap g above the first"
        )
        template = "d = {h} - {y} (c {c}, φlink {l}, g {g})"
        y = steel_depth(rules, used_t)
        values = {"h": shape.h_mm, "y": y, **common, "g": rules.layer_gap_mm}
    steps = [
        trace.step(
            id=f"{prefix}.d",
            group=GEOMETRY_GROUP,
            title="Effective depth d",
            clause=GEOMETRY_CLAUSE,
            formula=formula,
            template=template,
            values=values,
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
    chosen = detailing.tension_bars if detailing is not None else None
    if chosen is not None and used_mm is not None and chosen.is_simple:
        steps.append(
            trace.step(
                id=f"{prefix}.bar_size",
                group=GEOMETRY_GROUP,
                title="Bar size used for d = bar size chosen",
                clause=GEOMETRY_CLAUSE,
                formula="φ (in d) = φ (bars chosen)",
                template="φ = {p}",
                values={"p": used_mm},
                value=chosen.diameter_mm,
                unit="mm",
                limit=used_mm,
                comparator="==",
            )
        )
    elif chosen is not None:
        used_y, chosen_y = steel_depth(rules, used_t), steel_depth(rules, chosen)
        steps.append(
            trace.step(
                id=f"{prefix}.bar_size",
                group=GEOMETRY_GROUP,
                title="Steel centroid used for d = centroid of the bars chosen",
                clause=GEOMETRY_CLAUSE,
                formula="ȳ (in d) = ȳ (bars chosen)",
                template="ȳ = {y}",
                values={"y": used_y},
                value=chosen_y,
                unit="mm",
                limit=used_y,
                comparator="==",
            )
        )
    return tuple(steps)


def _tension_area(source: DesignedSection | None) -> float | None:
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


def top_bar_assumption(element_id: str) -> CalcStep:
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


def _section_summary(sec: DesignedSection) -> SectionSummary:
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
        sec.case.element_id,
    )


def _shear_summary(
    line: LineSections,
    element_id: str,
    location: str,
    shear_N: float,
    case: ShearCase,
    result: ShearResultLike,
) -> SectionSummary:
    spacing = line.code_inputs.link_spacing_mm(result)
    links = case.links
    text = "" if not spacing else f"φ{links.diameter_mm:g} {links.legs} legs @ {spacing:.0f}"
    return SectionSummary(
        location, "shear", shear_N, case.section.d_mm, text, result.status, element_id=element_id
    )
