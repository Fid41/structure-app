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
- Grade: the next grade in the materials' `suggested_grades_MPa` (BS 8110 C25-C40,
  EC2 C25/30-C40/50); the field is the materials' `grade_field` (fcu_MPa / fck_MPa).
Cover is never suggested (founder, 2026-11-12): the engineer chooses it.

Code-agnostic (spec 07 step 3c): nothing here imports a design code. Each case carries
`design`, the code's function that re-runs it (`bs8110.beam_section.design_section_case`,
`ec2.beam_section.section_designer(...)`, and the `design_shear_case` of each code). The
materials give the grade field, the suggested grades and labels, and the bar label letter.

Self-weight: a deeper or wider beam weighs more. Where the case has `loading` (whole
beam, characteristic loads and the concrete unit weight), depth and width candidates are
re-analysed with the added self-weight on every span (the section is taken as uniform
along the beam; EI is left as given) before they are verified. Without `loading` they
are verified for the current M or V, and the message says to re-analyse after applying.

Documented exceptions (no change offered here passes, so no suggestion): BS 8110
cantilever over 10 m (its fail step asks for the deflection to be calculated) and Table 3.3
cover; EC2 link cover, and bond cover where no smaller bars pass (the fail step states the
cover needed).

Practice limits below are founder rules (2026-11-12), not code clauses.
"""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Literal, Protocol, Self

from engine.analysis.beam_model import BeamModel, LoadCase
from engine.analysis.patterns import PatternResult, analyse_patterns
from engine.calc_trace import CalcStep, Suggestion
from engine.calc_trace.types import ResultStatus
from engine.codes.base import DesignCode
from engine.design.beam_geometry import BeamSection, Face, Links, gross_area_mm2
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM, MIN_BARS, BarArrangement, layered_arrangements
from engine.units import kn_per_m_to_n_per_mm, mm_to_m, n_to_kn, nmm_to_knm

SIZE_STEP_MM = 25.0
MAX_SUGGESTED_H_MM = 1500.0
MAX_SUGGESTED_B_MM = 1000.0
REANALYSE_NOTE = "verified for current loads; re-analyse after applying"
# d and d' are recomputed for the bars the check chooses, as the design does
# (`beam_sections.MAX_DEPTH_PASSES`), so an offered size passes on re-run.
SETTLE_PASSES = 3
D_TOLERANCE_MM = 1e-9
_MIN_LINK_LEGS = 2
MAX_LAYERED_CANDIDATES = 24

SpanEnd = Literal["left", "right"]


class Designed(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...

    @property
    def status(self) -> ResultStatus: ...


class GradedMaterials(Protocol):
    """Concrete grade interface of a code's materials."""

    @property
    def grade_field(self) -> str: ...

    @property
    def grade_MPa(self) -> float: ...

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]: ...

    def grade_label(self, grade_MPa: float) -> str: ...

    def with_grade(self, grade_MPa: float) -> Self: ...


class BeamMaterialsLike(GradedMaterials, Protocol):
    """Section materials: the grade interface plus the bar label letter."""

    def bar_prefix(self, mark: str) -> str: ...


class DetailingSettings(Protocol):
    @property
    def cover_mm(self) -> float: ...

    @property
    def link_diameter_mm(self) -> float: ...

    @property
    def min_main_bar_mm(self) -> float: ...

    @property
    def max_main_bar_mm(self) -> float: ...

    @property
    def layer_gap_mm(self) -> float: ...

    @property
    def bar_mark(self) -> str: ...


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
    """Inputs of a code's section design for one section, plus optional whole-beam
    loading. `support` is the code's support literal; `design` re-runs the case with that
    code (it checks that the case's code, materials and inputs are its own)."""

    element_id: str
    location: str
    face: Face
    support: str
    span_mm: float
    section: BeamSection
    materials: BeamMaterialsLike
    inputs: DetailingSettings
    moment_Nmm: float
    code: DesignCode
    design: "Callable[[SectionCase], Designed]"
    tension_bars: BarArrangement | None = None
    loading: BeamLoading | None = None
    # Governing load arrangement, printed with the design moment (display only).
    governing_case: str = ""


@dataclass(frozen=True)
class ShearCase:
    """Inputs of a code's shear design for one section, plus optional whole-beam loading."""

    element_id: str
    location: str
    section: BeamSection
    materials: GradedMaterials
    links: Links
    shear_N: float
    as_provided_mm2: float
    code: DesignCode
    design: "Callable[[ShearCase], Designed]"
    loading: BeamLoading | None = None


@dataclass(frozen=True)
class _Candidate[T]:
    case: T
    field: str
    proposed_value: float | str
    message: str


def suggest_section_fixes(case: SectionCase) -> tuple[Suggestion, ...]:
    """Verified fixes for a failing section (flexure, detailing, deflection); () if it passes."""
    _check_loading(case.loading, for_shear=False, face=case.face)
    families: tuple[Iterable[_Candidate[SectionCase]], ...] = (
        _bar_candidates(case),
        _size_candidates(case, "h_mm", _with_section_moment),
        _size_candidates(case, "b_mm", _with_section_moment),
        _grade_candidates(case),
    )
    return _verified(case, _settled, families, as_shown=case.design)


def suggest_shear_fixes(case: ShearCase) -> tuple[Suggestion, ...]:
    """Verified fixes for a failing shear design; () if it passes."""
    _check_loading(case.loading, for_shear=True, face=None)
    families: tuple[Iterable[_Candidate[ShearCase]], ...] = (
        _leg_candidates(case),
        _size_candidates(case, "h_mm", _with_shear),
        _size_candidates(case, "b_mm", _with_shear),
        _grade_candidates(case),
    )
    return _verified(case, case.design, families)


def _verified[T](
    case: T,
    design: Callable[[T], Designed],
    families: tuple[Iterable[_Candidate[T]], ...],
    as_shown: Callable[[T], Designed] | None = None,
) -> tuple[Suggestion, ...]:
    """First passing candidate of each family, in family order. `as_shown` judges the
    original as it is displayed (default `design`); candidates are judged by `design`."""
    original = (as_shown or design)(case)
    if original.status == "pass":
        return ()
    failing = tuple(s.id for s in original.steps if s.check and s.check.status == "fail")
    found: list[Suggestion] = []
    for family in families:
        passing = next((c for c in family if design(c.case).status == "pass"), None)
        if passing is not None:
            message = _settled_message(passing)
            found.append(Suggestion(message, passing.field, passing.proposed_value, failing))
    return tuple(found)


def _settled(case: SectionCase) -> Designed:
    """The design of `case` with d and d' recomputed for the bars it chooses (at most
    `SETTLE_PASSES` designs), as `beam_sections` designs a section."""
    return _settle(case)[1]


def _settle(case: SectionCase) -> tuple[SectionCase, Designed]:
    current, design = case, case.design(case)
    for _ in range(SETTLE_PASSES - 1):
        section = _on_chosen_bars(current, design)
        if section is None:
            break
        current = replace(current, section=section)
        design = current.design(current)
    return current, design


def _on_chosen_bars(case: SectionCase, design: Designed) -> BeamSection | None:
    """The section with d, d' for the bars chosen, or None when they already match."""
    detailing = getattr(design, "detailing", None)
    if detailing is None:
        return None
    to_bars = case.inputs.cover_mm + case.inputs.link_diameter_mm
    section = case.section
    d_mm, d2_mm = section.d_mm, section.d2_mm
    tension = getattr(detailing, "tension_bars", None)
    compression = getattr(detailing, "compression_bars", None)
    if tension is not None:
        d_mm = section.h_mm - tension.centroid_mm(to_bars, case.inputs.layer_gap_mm)
    if compression is not None:
        d2_mm = to_bars + compression.diameter_mm / 2
    if abs(d_mm - section.d_mm) <= D_TOLERANCE_MM and abs(d2_mm - section.d2_mm) <= D_TOLERANCE_MM:
        return None
    return replace(section, d_mm=d_mm, d2_mm=d2_mm)


def _settled_message[T](candidate: _Candidate[T]) -> str:
    """An h suggestion states the d of the bars it settled on."""
    case = candidate.case
    if candidate.field != "h_mm" or not isinstance(case, SectionCase):
        return candidate.message
    settled = _settle(case)[0].section.d_mm
    return candidate.message.replace(f"(d {case.section.d_mm:g} mm)", f"(d {settled:g} mm)", 1)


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
        if case.inputs.min_main_bar_mm <= phi <= case.inputs.max_main_bar_mm
        for n in range(MIN_BARS, int(width // phi) + 1)
        if BarArrangement(n, phi) != case.tension_bars
    ]
    sizes = [
        x
        for x in BAR_DIAMETERS_MM
        if case.inputs.min_main_bar_mm <= x <= case.inputs.max_main_bar_mm
    ]
    # Two sizes or two layers: the smallest arrangements giving the steel the section needs,
    # at most a few (engine choice, spec 18 step 4: every candidate costs a design).
    detailing = getattr(case.design(case), "detailing", None)
    need_mm2 = float(getattr(detailing, "as_design_mm2", 0.0))
    layered = sorted(
        (x for x in layered_arrangements(width, sizes) if x.area_mm2 >= need_mm2),
        key=lambda o: (o.area_mm2, o.bars),
    )[:MAX_LAYERED_CANDIDATES]
    for bars in (
        *sorted(options, key=lambda o: (o.area_mm2, o.count)),
        *layered,
    ):
        label = bars.label(case.materials.bar_prefix(case.inputs.bar_mark))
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


def _reanalyse(
    loading: BeamLoading, code: DesignCode, old: BeamSection, new: BeamSection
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
    materials = case.materials
    current = materials.grade_MPa
    for grade in materials.suggested_grades_MPa:
        if grade > current:
            label, was = materials.grade_label(grade), materials.grade_label(current)
            message = f"Use concrete grade {label} (from {was})"
            new_case = replace(case, materials=materials.with_grade(grade))
            yield _Candidate(new_case, materials.grade_field, grade, message)
