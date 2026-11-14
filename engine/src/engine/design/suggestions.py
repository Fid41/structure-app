"""Suggested fixes for failing beam checks (spec 04 step 4, unit 2.6).

For a failing section, try one fix type at a time in the order of spec 04 §2 (bars or
links, then depth, then width, then concrete grade). For each type, keep the smallest
change whose re-run design passes every check. The engine never applies a suggestion.
The input case is frozen and is only copied with `dataclasses.replace`.

Fix types:
- Bars: one-layer tension arrangements Y10-Y40 (smallest area, then fewer bars). For
  shear: more link legs.
- Depth: h in 25 mm steps up to 1500 mm, d moved by the same amount (d' and hf fixed).
- Width: b (bw) in 25 mm steps up to 1000 mm, and never past bf.
- Grade: the next fcu in C25-C40 (cap `MAX_SUGGESTED_FCU_MPa`).
Cover is never suggested (founder, 2026-11-12): the engineer chooses it.

Self-weight: a deeper or wider beam weighs more. Where the case has `loading` (whole
beam, characteristic loads and the concrete unit weight), depth and width candidates are
re-analysed with the added self-weight on every span (the section is taken as uniform
along the beam; EI is left as given) before they are verified. Without `loading` they
are verified for the current M or V, and the message says to re-analyse after applying.

A cantilever over 10 m fails the span/depth method itself; no size change passes, so it
gets no suggestion (documented exception, founder 2026-11-12). Its fail step asks for the
deflection to be calculated.

Practice limits below are founder rules (2026-11-12), not code clauses.
"""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from engine.analysis.beam_model import BeamModel, LoadCase
from engine.analysis.patterns import PatternResult, analyse_patterns
from engine.calc_trace import CalcStep, Suggestion
from engine.calc_trace.types import ResultStatus
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, Flange
from engine.codes.bs8110.beam_deflection import SupportCondition
from engine.codes.bs8110.beam_detailing import DetailingInputs
from engine.codes.bs8110.beam_section import design_section
from engine.codes.bs8110.beam_shear import Links, ShearMaterials, design_shear
from engine.codes.bs8110.code import BS8110
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM, MIN_BARS, BarArrangement
from engine.units import kn_per_m_to_n_per_mm, mm_to_m, n_to_kn, nmm_to_knm

SIZE_STEP_MM = 25.0
MAX_SUGGESTED_H_MM = 1500.0
MAX_SUGGESTED_B_MM = 1000.0
SUGGESTED_GRADES_MPa = (25.0, 30.0, 35.0, 40.0)
MAX_SUGGESTED_FCU_MPa = 40.0
REANALYSE_NOTE = "verified for current loads; re-analyse after applying"
_MIN_LINK_LEGS = 2

SpanEnd = Literal["left", "right"]


class _Designed(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...

    @property
    def status(self) -> ResultStatus: ...


@dataclass(frozen=True)
class BeamLoading:
    """Whole-beam analysis inputs, so a size change can be re-analysed.

    `dead` holds the current self-weight; only the added self-weight of a larger section
    is added. The design value is read at `span_index`: the peak sagging moment in the
    span (`end` None), or the value at its `end` (hogging moment, or shear).
    """

    model: BeamModel
    dead: LoadCase
    imposed: LoadCase
    concrete_unit_weight_kN_per_m3: float
    span_index: int
    end: SpanEnd | None = None


@dataclass(frozen=True)
class SectionCase:
    """Inputs of `design_section` for one section, plus optional whole-beam loading."""

    element_id: str
    location: str
    face: Face
    support: SupportCondition
    span_mm: float
    section: BeamSection
    materials: BeamMaterials
    inputs: DetailingInputs
    moment_Nmm: float
    code: BS8110
    tension_bars: BarArrangement | None = None
    loading: BeamLoading | None = None


@dataclass(frozen=True)
class ShearCase:
    """Inputs of `design_shear` for one section, plus optional whole-beam loading."""

    element_id: str
    location: str
    section: BeamSection
    materials: ShearMaterials
    links: Links
    shear_N: float
    as_provided_mm2: float
    code: BS8110
    loading: BeamLoading | None = None


@dataclass(frozen=True)
class _Candidate[T]:
    case: T
    field: str
    proposed_value: float | str
    message: str


def design_section_case(case: SectionCase) -> _Designed:
    return design_section(
        element_id=case.element_id,
        location=case.location,
        face=case.face,
        support=case.support,
        span_mm=case.span_mm,
        section=case.section,
        materials=case.materials,
        inputs=case.inputs,
        moment_Nmm=case.moment_Nmm,
        code=case.code,
        tension_bars=case.tension_bars,
    )


def design_shear_case(case: ShearCase) -> _Designed:
    return design_shear(
        element_id=case.element_id,
        location=case.location,
        section=case.section,
        materials=case.materials,
        links=case.links,
        shear_N=case.shear_N,
        as_provided_mm2=case.as_provided_mm2,
        code=case.code,
    )


def suggest_section_fixes(
    case: SectionCase, design: Callable[[SectionCase], _Designed] = design_section_case
) -> tuple[Suggestion, ...]:
    """Verified fixes for a failing section (flexure, detailing, deflection); () if it passes."""
    _check_loading(case.loading, for_shear=False, face=case.face)
    families: tuple[Iterable[_Candidate[SectionCase]], ...] = (
        _bar_candidates(case),
        _size_candidates(case, "h_mm", _with_section_moment),
        _size_candidates(case, "b_mm", _with_section_moment),
        _grade_candidates(case),
    )
    return _verified(case, design, families)


def suggest_shear_fixes(
    case: ShearCase, design: Callable[[ShearCase], _Designed] = design_shear_case
) -> tuple[Suggestion, ...]:
    """Verified fixes for a failing shear design; () if it passes."""
    _check_loading(case.loading, for_shear=True, face=None)
    families: tuple[Iterable[_Candidate[ShearCase]], ...] = (
        _leg_candidates(case),
        _size_candidates(case, "h_mm", _with_shear),
        _size_candidates(case, "b_mm", _with_shear),
        _grade_candidates(case),
    )
    return _verified(case, design, families)


def _verified[T](
    case: T,
    design: Callable[[T], _Designed],
    families: tuple[Iterable[_Candidate[T]], ...],
) -> tuple[Suggestion, ...]:
    """First passing candidate of each family, in family order."""
    original = design(case)
    if original.status == "pass":
        return ()
    failing = tuple(s.id for s in original.steps if s.check and s.check.status == "fail")
    found: list[Suggestion] = []
    for family in families:
        passing = next((c for c in family if design(c.case).status == "pass"), None)
        if passing is not None:
            found.append(
                Suggestion(passing.message, passing.field, passing.proposed_value, failing)
            )
    return tuple(found)


def _check_loading(loading: BeamLoading | None, *, for_shear: bool, face: Face | None) -> None:
    if loading is None:
        return
    if not 0 <= loading.span_index < loading.model.span_count:
        raise DesignInputError(f"loading span_index {loading.span_index} is out of range")
    if loading.concrete_unit_weight_kN_per_m3 <= 0:
        raise DesignInputError("concrete_unit_weight_kN_per_m3 must be > 0")
    needs_end = for_shear or face == "hogging"
    if needs_end != (loading.end is not None):
        what = "shear or hogging" if needs_end else "sagging"
        raise DesignInputError(f"loading.end must be {'set' if needs_end else 'None'} for {what}")


# --- bars and links -------------------------------------------------------------------


def _bar_candidates(case: SectionCase) -> Iterator[_Candidate[SectionCase]]:
    width = case.section.b_mm - 2 * (case.inputs.cover_mm + case.inputs.link_diameter_mm)
    options = [
        BarArrangement(n, phi)
        for phi in BAR_DIAMETERS_MM
        if phi >= case.inputs.min_main_bar_mm
        for n in range(MIN_BARS, int(width // phi) + 1)
        if BarArrangement(n, phi) != case.tension_bars
    ]
    for bars in sorted(options, key=lambda o: (o.area_mm2, o.count)):
        label = bars.label("R" if case.materials.fy_MPa < 460 else "Y")
        message = f"Use {label} tension bars (As,prov {bars.area_mm2:.0f} mm²)"
        yield _Candidate(replace(case, tension_bars=bars), "tension_bars", label, message)


def _leg_candidates(case: ShearCase) -> Iterator[_Candidate[ShearCase]]:
    links = case.links
    inside = case.section.b_mm - 2 * links.cover_mm - links.diameter_mm
    for legs in range(max(links.legs + 1, _MIN_LINK_LEGS), int(inside // links.diameter_mm) + 2):
        message = f"Use {legs}-leg links (from {links.legs})"
        yield _Candidate(
            replace(case, links=replace(links, legs=legs)), "links.legs", legs, message
        )


# --- depth and width ------------------------------------------------------------------


def _size_candidates[C: (SectionCase, ShearCase)](
    case: C,
    field: Literal["h_mm", "b_mm"],
    with_effects: Callable[[C, BeamSection], tuple[C, str]],
) -> Iterator[_Candidate[C]]:
    section = case.section
    current = section.h_mm if field == "h_mm" else section.b_mm
    limit = MAX_SUGGESTED_H_MM if field == "h_mm" else MAX_SUGGESTED_B_MM
    if field == "b_mm" and section.flange is not None:
        limit = min(limit, section.flange.bf_mm)
    value = current + SIZE_STEP_MM
    while value <= limit:
        if field == "h_mm":
            grown = replace(section, h_mm=value, d_mm=section.d_mm + value - current)
            what = f"Increase h from {current:g} to {value:g} mm (d {grown.d_mm:g} mm)"
        else:
            grown = replace(section, b_mm=value)
            what = f"Increase b from {current:g} to {value:g} mm"
        new_case, effect = with_effects(case, grown)
        yield _Candidate(new_case, field, value, f"{what}; {effect}")
        value += SIZE_STEP_MM


def _with_section_moment(case: SectionCase, grown: BeamSection) -> tuple[SectionCase, str]:
    if case.loading is None:
        return replace(case, section=grown), REANALYSE_NOTE
    result, w_kN_per_m = _reanalyse(case.loading, case.code, case.section, grown)
    moment = _design_moment_Nmm(result, case.loading, case.face)
    note = (
        f"re-analysed with added self-weight {w_kN_per_m:.2f} kN/m: "
        f"M = {nmm_to_knm(moment):.1f} kN·m"
    )
    return replace(case, section=grown, moment_Nmm=moment), note


def _with_shear(case: ShearCase, grown: BeamSection) -> tuple[ShearCase, str]:
    if case.loading is None:
        return replace(case, section=grown), REANALYSE_NOTE
    result, w_kN_per_m = _reanalyse(case.loading, case.code, case.section, grown)
    shear = _design_shear_N(result, case.loading)
    note = f"re-analysed with added self-weight {w_kN_per_m:.2f} kN/m: V = {n_to_kn(shear):.1f} kN"
    return replace(case, section=grown, shear_N=shear), note


def gross_area_mm2(section: BeamSection) -> float:
    flange: Flange | None = section.flange
    outstand = 0.0 if flange is None else (flange.bf_mm - section.b_mm) * flange.hf_mm
    return section.b_mm * section.h_mm + outstand


def _reanalyse(
    loading: BeamLoading, code: BS8110, old: BeamSection, new: BeamSection
) -> tuple[PatternResult, float]:
    """Analyse with the added self-weight on every span; returns it in kN/m too."""
    added_m2 = mm_to_m(mm_to_m(gross_area_mm2(new) - gross_area_mm2(old)))
    w_kN_per_m = added_m2 * loading.concrete_unit_weight_kN_per_m3
    w_N_per_mm = kn_per_m_to_n_per_mm(w_kN_per_m)
    extra = tuple(loading.model.udl(i, w_N_per_mm) for i in range(loading.model.span_count))
    dead = replace(loading.dead, loads=(*loading.dead.loads, *extra))
    result = analyse_patterns(loading.model, dead, loading.imposed, code)
    return result, w_kN_per_m


def _design_moment_Nmm(result: PatternResult, loading: BeamLoading, face: Face) -> float:
    env = result.spans[loading.span_index]
    if face == "sagging":
        return max((*env.moment_max_Nmm, *(p.moment_max_Nmm for p in env.critical_points)))
    k = 0 if loading.end == "left" else -1
    return abs(env.moment_min_Nmm[k])


def _design_shear_N(result: PatternResult, loading: BeamLoading) -> float:
    env = result.spans[loading.span_index]
    k = 0 if loading.end == "left" else -1
    return max(abs(env.shear_max_N[k]), abs(env.shear_min_N[k]))


# --- grade ----------------------------------------------------------------------------


def _grade_candidates[C: (SectionCase, ShearCase)](case: C) -> Iterator[_Candidate[C]]:
    fcu = case.materials.fcu_MPa
    for grade in SUGGESTED_GRADES_MPa:
        if fcu < grade <= MAX_SUGGESTED_FCU_MPa:
            materials = replace(case.materials, fcu_MPa=grade)
            message = f"Use concrete grade C{grade:g} (from C{fcu:g})"
            yield _Candidate(replace(case, materials=materials), "fcu_MPa", grade, message)
