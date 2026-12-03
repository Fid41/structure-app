"""Suggested fixes (spec 04 step 4, unit 2.6).

Every failing edge case from unit 2.5b gets at least one suggestion. Each suggestion is
applied here by the test itself (not by the engine) and re-designed with
`design_section` / `design_shear` directly, so "verified" is checked independently.

Self-weight case (hand calc): simply supported 9 m, gk 7, qk 3 kN/m, b 300, h 400,
concrete 24 kN/m³ (a test input; the engine takes the unit weight from the caller).
ULS w = 1.4 × 7 + 1.6 × 3 = 14.6 kN/m, M = 14.6 × 9² / 8 = 147.825 kN·m.
h 475: added 0.3 × 0.075 × 24 = 0.54 kN/m → M = (1.4 × 7.54 + 4.8) × 81/8 = 155.48 kN·m.
h 500: added 0.3 × 0.100 × 24 = 0.72 kN/m → M = (1.4 × 7.72 + 4.8) × 81/8 = 158.031 kN·m.
"""

from dataclasses import replace
from typing import Any

import pytest

from design.settle import settled_status
from engine.analysis.beam_model import BeamModel, LoadCase, SupportType
from engine.calc_trace import CalcStep, Suggestion
from engine.calc_trace.schemas import SuggestionModel
from engine.codes.base import CodeSettings
from engine.codes.bs8110 import BS8110
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, Flange
from engine.codes.bs8110.beam_deflection import SupportCondition
from engine.codes.bs8110.beam_detailing import DetailingInputs
from engine.codes.bs8110.beam_section import design_section, design_section_case
from engine.codes.bs8110.beam_shear import (
    Links,
    ShearMaterials,
    design_shear,
    design_shear_case,
)
from engine.codes.bs8110.edition import BS8110Edition
from engine.design.errors import DesignInputError
from engine.design.suggestions import (
    REANALYSE_NOTE,
    BeamLoading,
    SectionCase,
    ShearCase,
    suggest_section_fixes,
    suggest_shear_fixes,
)
from engine.detailing.bars import BarArrangement
from engine.units import kn_per_m_to_n_per_mm

AMD3 = BS8110()
ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
SECTION = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
C30 = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)
INPUTS = DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, exposure="mild")
FAMILY_ORDER = ["tension_bars", "links.legs", "h_mm", "b_mm", "fcu_MPa"]


def _section_case(
    moment_kNm: float,
    *,
    section: BeamSection = SECTION,
    face: Face = "sagging",
    support: SupportCondition = "simply_supported",
    span_mm: float = 6000.0,
    materials: BeamMaterials = C30,
    inputs: DetailingInputs = INPUTS,
    code: BS8110 = AMD3,
    tension_bars: BarArrangement | None = None,
) -> SectionCase:
    return SectionCase(
        element_id="B1",
        location="s1",
        face=face,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=materials,
        inputs=inputs,
        moment_Nmm=moment_kNm * 1e6,
        code=code,
        design=design_section_case,
        tension_bars=tension_bars,
    )


def _shear_case(
    shear_kN: float, *, section: BeamSection = SECTION, links: Links | None = None
) -> ShearCase:
    return ShearCase(
        element_id="B1",
        location="supportA",
        section=section,
        materials=ShearMaterials(fcu_MPa=30.0, fyv_MPa=460.0),
        links=links or Links(diameter_mm=10.0, legs=2, cover_mm=30.0),
        shear_N=shear_kN * 1e3,
        as_provided_mm2=942.0,
        code=AMD3,
        design=design_shear_case,
    )


def _grown(section: BeamSection, s: Suggestion) -> BeamSection:
    value = float(s.proposed_value)
    if s.field == "h_mm":
        return replace(section, h_mm=value, d_mm=section.d_mm + value - section.h_mm)
    if s.field == "b_mm":
        return replace(section, b_mm=value)
    return section


def _apply_section(case: SectionCase, s: Suggestion) -> SectionCase:
    """The engineer applying a suggestion by hand (current M kept: no loading)."""
    if s.field == "tension_bars":
        count, diameter = str(s.proposed_value).split("Y")
        return replace(case, tension_bars=BarArrangement(int(count), float(diameter)))
    if s.field == "fcu_MPa":
        return replace(case, materials=case.materials.with_grade(float(s.proposed_value)))
    return replace(case, section=_grown(case.section, s))


def _apply_shear(case: ShearCase, s: Suggestion) -> ShearCase:
    if s.field == "links.legs":
        return replace(case, links=replace(case.links, legs=int(s.proposed_value)))
    if s.field == "fcu_MPa":
        return replace(case, materials=case.materials.with_grade(float(s.proposed_value)))
    return replace(case, section=_grown(case.section, s))


def _redesign_section(case: SectionCase) -> str:
    """Independent re-run, d and d' settled on the bars chosen (as the real design)."""
    assert isinstance(case.materials, BeamMaterials)
    assert isinstance(case.inputs, DetailingInputs)
    assert isinstance(case.code, BS8110)
    assert case.support in ("simply_supported", "continuous", "cantilever")
    materials, inputs, code = case.materials, case.inputs, case.code

    def design(section: BeamSection) -> Any:
        return design_section(
            element_id=case.element_id,
            location=case.location,
            face=case.face,
            support=case.support,  # type: ignore[arg-type]
            span_mm=case.span_mm,
            section=section,
            materials=materials,
            inputs=inputs,
            moment_Nmm=case.moment_Nmm,
            code=code,
            tension_bars=case.tension_bars,
        )

    return settled_status(
        case.section, inputs.cover_mm, inputs.link_diameter_mm, design, inputs.layer_gap_mm
    )


def _redesign_shear(case: ShearCase) -> str:
    assert isinstance(case.materials, ShearMaterials)
    assert isinstance(case.code, BS8110)
    return design_shear(
        element_id=case.element_id,
        location=case.location,
        section=case.section,
        materials=case.materials,
        links=case.links,
        shear_N=case.shear_N,
        as_provided_mm2=case.as_provided_mm2,
        code=case.code,
    ).status


def _failing_ids(steps: tuple[CalcStep, ...]) -> tuple[str, ...]:
    return tuple(s.id for s in steps if s.check and s.check.status == "fail")


FAILING_SECTIONS = {
    # unit 2.5b edge cases (test_beam_edge_cases.py)
    "max steel exceeded": _section_case(600.0, section=BeamSection(600.0, 300.0, 240.0, 60.0)),
    # Bars pinned to the arrangement each scenario was built with (selected before the 1.2
    # practicality rule, founder 2026-11-15), so the scenario still fails as designed.
    "deflection fail": _section_case(
        150.0,
        section=BeamSection(300.0, 400.0, 340.0, 50.0),
        span_mm=9000.0,
        tension_bars=BarArrangement(4, 20.0),
    ),
    "flanged hf >= 0.45d": _section_case(
        300.0, section=BeamSection(200.0, 350.0, 300.0, 40.0, Flange(bf_mm=600.0, hf_mm=150.0))
    ),
    # layer gap 10 mm < 2 hagg / 3 = 13.3 mm: no second layer, so nothing fits (spec 18 step 4)
    "no bars fit": _section_case(1200.0, inputs=replace(INPUTS, layer_gap_mm=10.0)),
    "deflection fail, more bars fix it": _section_case(
        150.0,
        section=BeamSection(300.0, 450.0, 390.0, 50.0),
        span_mm=8000.0,
        tension_bars=BarArrangement(4, 20.0),
    ),
    "grade not permitted (original edition)": _section_case(
        100.0, materials=BeamMaterials(25.0, 460.0), code=ORIGINAL
    ),
}
FAILING_SHEAR = {
    "v > vmax": _shear_case(800.0),
    "lateral leg spacing": _shear_case(300.0, section=BeamSection(900.0, 600.0, 540.0, 50.0)),
}


@pytest.mark.parametrize("name", FAILING_SECTIONS)
def test_every_failing_section_gets_a_verified_suggestion(name: str) -> None:
    case = FAILING_SECTIONS[name]
    original = design_section_case(case)
    assert original.status == "fail"
    suggestions = suggest_section_fixes(case)
    assert suggestions
    for s in suggestions:
        assert _redesign_section(_apply_section(case, s)) == "pass", s.message
        assert s.check_ids == _failing_ids(original.steps)


@pytest.mark.parametrize("name", FAILING_SHEAR)
def test_every_failing_shear_gets_a_verified_suggestion(name: str) -> None:
    case = FAILING_SHEAR[name]
    original = design_shear_case(case)
    assert original.status == "fail"
    suggestions = suggest_shear_fixes(case)
    assert suggestions
    for s in suggestions:
        assert _redesign_shear(_apply_shear(case, s)) == "pass", s.message
        assert s.check_ids == _failing_ids(original.steps)


@pytest.mark.parametrize("name", [*FAILING_SECTIONS, *FAILING_SHEAR])
def test_one_suggestion_per_fix_type_in_spec_order(name: str) -> None:
    if name in FAILING_SECTIONS:
        fields = [s.field for s in suggest_section_fixes(FAILING_SECTIONS[name])]
    else:
        fields = [s.field for s in suggest_shear_fixes(FAILING_SHEAR[name])]
    assert len(fields) == len(set(fields))
    assert fields == sorted(fields, key=FAMILY_ORDER.index)


@pytest.mark.parametrize("name", FAILING_SECTIONS)
def test_size_suggestions_are_the_smallest_25_mm_step(name: str) -> None:
    case = FAILING_SECTIONS[name]
    for s in suggest_section_fixes(case):
        if s.field not in ("h_mm", "b_mm"):
            continue
        smaller = replace(s, proposed_value=float(s.proposed_value) - 25.0)
        current = case.section.h_mm if s.field == "h_mm" else case.section.b_mm
        if float(smaller.proposed_value) > current:
            assert _redesign_section(_apply_section(case, smaller)) == "fail"
        assert REANALYSE_NOTE in s.message


def test_expected_fixes_for_known_cases() -> None:
    def fields(name: str) -> dict[str, float | str]:
        return {s.field: s.proposed_value for s in suggest_section_fixes(FAILING_SECTIONS[name])}

    # h 475 since d is settled on the bars chosen (founder 2026-12-02: smallest passing size;
    # was 500 with d kept from the original bars), with the scenario's 4Y20 kept. (The
    # earlier b 1000 suggestion came from automatic Y12 bars in the wider section; with 4Y20
    # pinned no width up to 1000 passes.) Every suggestion is verified by re-running the design
    # (test_every_failing_section_gets_a_verified_suggestion).
    assert fields("deflection fail") == {"h_mm": 475.0}
    assert fields("deflection fail, more bars fix it")["tension_bars"] == "3Y25"
    assert fields("flanged hf >= 0.45d")["h_mm"] == 450.0  # d 400: 0.45d = 180 > hf 150
    assert fields("grade not permitted (original edition)")["fcu_MPa"] == 30.0
    shear = {s.field: s.proposed_value for s in suggest_shear_fixes(FAILING_SHEAR["v > vmax"])}
    # vmax = min(0.8√40, 5) = 5.0 ≥ v = 800e3/(300 × 540) = 4.94; C35 gives 4.73 < 4.94.
    assert shear["fcu_MPa"] == 40.0
    legs = suggest_shear_fixes(FAILING_SHEAR["lateral leg spacing"])
    assert legs[0].field == "links.legs" and legs[0].proposed_value == 3


def test_passing_design_has_no_suggestions() -> None:
    assert suggest_section_fixes(_section_case(150.0)) == ()
    assert suggest_shear_fixes(_shear_case(150.0)) == ()


def test_cantilever_over_10_m_has_no_suggestion_and_asks_for_calculation() -> None:
    case = _section_case(150.0, face="hogging", support="cantilever", span_mm=11_000.0)
    steps = {s.id.rsplit(".", 1)[1]: s for s in design_section_case(case).steps}
    assert steps["span_limit"].check is not None and steps["span_limit"].check.status == "fail"
    assert "Calculate deflection (BS 8110-2 Section 3)" in steps["span_limit"].substituted
    assert suggest_section_fixes(case) == ()


def test_grade_is_capped_at_c40() -> None:
    case = _section_case(
        100.0,
        materials=BeamMaterials(40.0, 460.0),
        code=ORIGINAL,
        inputs=replace(INPUTS, exposure="most_severe"),
    )
    assert design_section_case(case).status == "fail"  # most severe needs C50
    assert all(s.field != "fcu_MPa" for s in suggest_section_fixes(case))


def test_width_never_exceeds_the_flange() -> None:
    section = BeamSection(200.0, 350.0, 300.0, 40.0, Flange(bf_mm=250.0, hf_mm=150.0))
    for s in suggest_section_fixes(_section_case(300.0, section=section)):
        if s.field == "b_mm":
            assert float(s.proposed_value) <= 250.0


def test_input_case_is_not_modified() -> None:
    case = FAILING_SECTIONS["deflection fail"]
    before = replace(case)
    suggest_section_fixes(case)
    assert case == before


# --- self-weight ----------------------------------------------------------------------

MODEL = BeamModel((9000.0,), (SupportType.PINNED, SupportType.PINNED), 1e14)
DEAD = LoadCase("dead", (MODEL.udl(0, kn_per_m_to_n_per_mm(7.0)),))
IMPOSED = LoadCase("imposed", (MODEL.udl(0, kn_per_m_to_n_per_mm(3.0)),))
LOADING = BeamLoading(MODEL, DEAD, IMPOSED, concrete_unit_weight_kN_per_m3=24.0, span_index=0)
SHALLOW = BeamSection(300.0, 400.0, 340.0, 50.0)


def test_added_self_weight_changes_the_depth_suggestion() -> None:
    # 4Y20 pinned: the hand calc was made with the bars selected before the 1.2 rule.
    case = _section_case(
        147.825, section=SHALLOW, span_mm=9000.0, tension_bars=BarArrangement(4, 20.0)
    )
    without = {s.field: s for s in suggest_section_fixes(case)}
    assert without["h_mm"].proposed_value == 475.0  # current M kept

    loaded = replace(case, loading=LOADING)
    with_sw = {s.field: s for s in suggest_section_fixes(loaded)}
    s = with_sw["h_mm"]
    # 475 since d is settled on the bars chosen (founder 2026-12-02; was 500 with d kept
    # from the original bars). Hand calc, 9 m simply supported, gk 7 + added self-weight
    # 0.3 × (h - 0.4) × 24, qk 3: h 475 → 0.54 kN/m, w = 1.4 × 7.54 + 1.6 × 3 = 15.356 kN/m,
    # M = 15.356 × 9² / 8 = 155.48 kN·m; h 450 → 0.36 kN/m, M = 152.93 kN·m.
    assert s.proposed_value == 475.0
    assert "added self-weight 0.54 kN/m: M = 155.5 kN·m" in s.message
    assert REANALYSE_NOTE not in s.message
    # Independent check: h 450 with its own self-weight fails, h 475 passes.
    at_450 = replace(case, section=_grown(SHALLOW, replace(s, proposed_value=450.0)))
    assert _redesign_section(replace(at_450, moment_Nmm=152.928e6)) == "fail"
    at_475 = replace(case, section=_grown(SHALLOW, s), moment_Nmm=155.4806e6)
    assert _redesign_section(at_475) == "pass"


def test_shear_is_reanalysed_with_added_self_weight() -> None:
    # 6 m span, gk 150, qk 100 kN/m: V = (1.4 × 150 + 1.6 × 100) × 3 = 1110 kN.
    model = BeamModel((6000.0,), (SupportType.PINNED, SupportType.PINNED), 1e14)
    loading = BeamLoading(
        model,
        LoadCase("dead", (model.udl(0, kn_per_m_to_n_per_mm(150.0)),)),
        LoadCase("imposed", (model.udl(0, kn_per_m_to_n_per_mm(100.0)),)),
        concrete_unit_weight_kN_per_m3=24.0,
        span_index=0,
        end="left",
    )
    case = replace(_shear_case(1110.0), loading=loading)
    s = next(s for s in suggest_shear_fixes(case) if s.field == "h_mm")
    added = 0.3 * (float(s.proposed_value) - 600.0) / 1000 * 24.0
    v_kN = (1.4 * (150.0 + added) + 1.6 * 100.0) * 3.0
    assert f"V = {v_kN:.1f} kN" in s.message
    grown = replace(case, section=_grown(SECTION, s), shear_N=v_kN * 1e3)
    assert _redesign_shear(grown) == "pass"


@pytest.mark.parametrize(
    ("loading", "face"),
    [
        (replace(LOADING, span_index=1), "sagging"),
        (replace(LOADING, end="left"), "sagging"),
        (LOADING, "hogging"),
        (replace(LOADING, concrete_unit_weight_kN_per_m3=0.0), "sagging"),
    ],
)
def test_invalid_loading_is_rejected(loading: BeamLoading, face: Face) -> None:
    case = replace(_section_case(147.825, face=face), loading=loading)
    with pytest.raises(DesignInputError):
        suggest_section_fixes(case)


def test_shear_loading_needs_an_end() -> None:
    with pytest.raises(DesignInputError):
        suggest_shear_fixes(replace(_shear_case(800.0), loading=LOADING))


def test_suggestion_round_trips_through_the_schema() -> None:
    s = suggest_section_fixes(FAILING_SECTIONS["deflection fail"])[0]
    model = SuggestionModel.model_validate_json(SuggestionModel.from_domain(s).model_dump_json())
    assert model.to_domain() == s
    assert model.check_ids == list(s.check_ids)


def test_table_3_3_cover_failure_states_the_fix_and_has_no_suggestion() -> None:
    # Documented exception (founder, 2026-11-12): cover is the engineer's choice.
    # Table 3.3, moderate exposure, C35: nominal cover 35 mm; 25 mm given.
    case = _section_case(
        150.0,
        materials=BeamMaterials(35.0, 460.0),
        inputs=DetailingInputs(
            cover_mm=25.0, link_diameter_mm=8.0, aggregate_mm=20.0, exposure="moderate"
        ),
        code=ORIGINAL,
    )
    steps = {s.id.rsplit(".", 1)[1]: s for s in design_section_case(case).steps}
    cover = steps["cover_durability"]
    assert cover.check is not None and cover.check.status == "fail"
    assert cover.substituted == (
        "Cover 25 mm < 35 mm required (Table 3.3, moderate, C35): "
        "increase cover to ≥ 35 mm or use a higher grade"
    )
    assert suggest_section_fixes(case) == ()
