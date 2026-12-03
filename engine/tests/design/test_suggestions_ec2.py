"""Suggested fixes for failing EC2 beams (spec 07 step 3c, unit 2.9).

The suggestion engine is code-agnostic: these cases use the EC2 design functions
(`section_designer`, `design_shear_case`). Every failing case gets at least one
suggestion, and each suggestion, applied by the test, is re-designed directly with the EC2
functions and passes. Documented exception: EC2 link cover (cover is never suggested).
"""

from dataclasses import replace
from typing import Any

import pytest

from design.settle import settled_status
from engine.analysis.beam_model import BeamModel, LoadCase, SupportType
from engine.calc_trace import Suggestion
from engine.codes.bs8110 import BS8110
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.beam_section import design_section_case
from engine.codes.ec2 import EC2
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.beam_section import design_section, section_designer
from engine.codes.ec2.beam_shear import EC2ShearMaterials, design_shear, design_shear_case
from engine.design.beam_geometry import BeamSection, Flange, Links
from engine.design.errors import DesignInputError
from engine.design.suggestions import (
    BeamLoading,
    SectionCase,
    ShearCase,
    suggest_section_fixes,
    suggest_shear_fixes,
)
from engine.detailing.bars import BarArrangement
from engine.units import kn_per_m_to_n_per_mm

UK = EC2()
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
INPUTS = EC2DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0)
COVER_40 = EC2DetailingInputs(cover_mm=40.0, link_diameter_mm=10.0, aggregate_mm=20.0)
RATIO = 0.6
FAMILY_ORDER = ["tension_bars", "links.legs", "h_mm", "b_mm", "fck_MPa"]


def _section_case(
    moment_kNm: float,
    section: BeamSection = FOUNDER,
    *,
    face: str = "sagging",
    support: str = "simply_supported",
    span_mm: float = 6000.0,
    inputs: EC2DetailingInputs = INPUTS,
    ratio: float = RATIO,
    bars: BarArrangement | None = None,
) -> SectionCase:
    return SectionCase(
        element_id="B1",
        location="s1",
        face=face,  # type: ignore[arg-type]
        support=support,
        span_mm=span_mm,
        section=section,
        materials=C30_500,
        inputs=inputs,
        moment_Nmm=moment_kNm * 1e6,
        code=UK,
        design=section_designer(ratio),
        tension_bars=bars,
    )


def _shear_case(
    shear_kN: float, section: BeamSection = FOUNDER, links: Links | None = None
) -> ShearCase:
    return ShearCase(
        element_id="B1",
        location="supportA",
        section=section,
        materials=EC2ShearMaterials(fck_MPa=30.0, fywk_MPa=500.0),
        links=links or Links(diameter_mm=10.0, legs=2, cover_mm=30.0),
        shear_N=shear_kN * 1e3,
        as_provided_mm2=1473.0,
        code=UK,
        design=design_shear_case,
    )


FAILING_SECTIONS: dict[str, tuple[SectionCase, float]] = {
    # name: (case, quasi-permanent ratio used by its designer)
    "max steel exceeded": (
        _section_case(
            550.0, BeamSection(600.0, 300.0, 240.0, 60.0), span_mm=2000.0, inputs=COVER_40
        ),
        RATIO,
    ),
    "deflection fail": (
        _section_case(150.0, BeamSection(300.0, 400.0, 340.0, 50.0), span_mm=9000.0),
        RATIO,
    ),
    "cantilever deflection": (
        _section_case(
            150.0,
            BeamSection(300.0, 450.0, 390.0, 50.0),
            face="hogging",
            support="cantilever",
            span_mm=3000.0,
        ),
        RATIO,
    ),
    "flanged Kw > K'": (
        _section_case(900.0, BeamSection(300.0, 600.0, 550.0, 50.0, Flange(600.0, 100.0))),
        RATIO,
    ),
    # layer gap 10 mm < max(φ, dg + 5, 20): no second layer, so nothing fits (spec 18 step 4)
    "no bars fit": (_section_case(1200.0, inputs=replace(INPUTS, layer_gap_mm=10.0)), RATIO),
    "crack control": (
        _section_case(
            250.0, BeamSection(600.0, 600.0, 550.0, 50.0), ratio=0.65, bars=BarArrangement(3, 25.0)
        ),
        0.65,
    ),
    "bond cover, smaller bars": (
        _section_case(
            250.0,
            inputs=EC2DetailingInputs(cover_mm=22.0, link_diameter_mm=8.0, aggregate_mm=20.0),
            bars=BarArrangement(3, 25.0),
        ),
        RATIO,
    ),
}
FAILING_SHEAR = {
    "VEd > VRd,max": _shear_case(800.0),
    "lateral leg spacing": _shear_case(300.0, BeamSection(900.0, 1000.0, 900.0, 50.0)),
}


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
        count, diameter = str(s.proposed_value).split(case.inputs.bar_mark)
        return replace(case, tension_bars=BarArrangement(int(count), float(diameter)))
    if s.field == "fck_MPa":
        return replace(case, materials=case.materials.with_grade(float(s.proposed_value)))
    return replace(case, section=_grown(case.section, s))


def _apply_shear(case: ShearCase, s: Suggestion) -> ShearCase:
    if s.field == "links.legs":
        return replace(case, links=replace(case.links, legs=int(s.proposed_value)))
    if s.field == "fck_MPa":
        return replace(case, materials=case.materials.with_grade(float(s.proposed_value)))
    return replace(case, section=_grown(case.section, s))


def _redesign_section(case: SectionCase, ratio: float) -> str:
    """Independent re-run with the EC2 function (not through `case.design`), d and d'
    settled on the bars chosen (as the real design)."""
    assert isinstance(case.materials, EC2BeamMaterials)
    assert isinstance(case.inputs, EC2DetailingInputs)
    materials, inputs = case.materials, case.inputs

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
            quasi_permanent_ratio=ratio,
            code=UK,
            tension_bars=case.tension_bars,
        )

    return settled_status(
        case.section, inputs.cover_mm, inputs.link_diameter_mm, design, inputs.layer_gap_mm
    )


def _redesign_shear(case: ShearCase) -> str:
    assert isinstance(case.materials, EC2ShearMaterials)
    return design_shear(
        element_id=case.element_id,
        location=case.location,
        section=case.section,
        materials=case.materials,
        links=case.links,
        shear_N=case.shear_N,
        as_provided_mm2=case.as_provided_mm2,
        code=UK,
    ).status


# --- every failure gets a verified suggestion -----------------------------------------


@pytest.mark.parametrize("name", FAILING_SECTIONS)
def test_every_failing_ec2_section_gets_a_verified_suggestion(name: str) -> None:
    case, ratio = FAILING_SECTIONS[name]
    assert _redesign_section(case, ratio) == "fail"
    suggestions = suggest_section_fixes(case)
    assert suggestions
    for s in suggestions:
        assert _redesign_section(_apply_section(case, s), ratio) == "pass", s.message


@pytest.mark.parametrize("name", FAILING_SHEAR)
def test_every_failing_ec2_shear_gets_a_verified_suggestion(name: str) -> None:
    case = FAILING_SHEAR[name]
    assert _redesign_shear(case) == "fail"
    suggestions = suggest_shear_fixes(case)
    assert suggestions
    for s in suggestions:
        assert _redesign_shear(_apply_shear(case, s)) == "pass", s.message


def test_suggestions_follow_spec_order_one_per_type() -> None:
    for case, _ in FAILING_SECTIONS.values():
        fields = [s.field for s in suggest_section_fixes(case)]
        assert fields == sorted(fields, key=FAMILY_ORDER.index)
        assert len(fields) == len(set(fields))
    for shear in FAILING_SHEAR.values():
        fields = [s.field for s in suggest_shear_fixes(shear)]
        assert fields == sorted(fields, key=FAMILY_ORDER.index)


def test_size_suggestions_are_the_smallest_25_mm_step() -> None:
    for case, ratio in FAILING_SECTIONS.values():
        for s in suggest_section_fixes(case):
            if s.field in ("h_mm", "b_mm"):
                smaller = replace(s, proposed_value=float(s.proposed_value) - 25.0)
                assert _redesign_section(_apply_section(case, smaller), ratio) == "fail"


def test_failing_check_ids_are_attached() -> None:
    case, _ = FAILING_SECTIONS["deflection fail"]
    (first, *_rest) = suggest_section_fixes(case)
    assert first.check_ids == ("beam.B1.deflection.s1.actual",)


# --- EC2 wording ----------------------------------------------------------------------


def test_grade_suggestion_uses_fck_and_ec2_labels() -> None:
    s = next(s for s in suggest_shear_fixes(FAILING_SHEAR["VEd > VRd,max"]) if s.field == "fck_MPa")
    assert s.proposed_value == 35.0
    assert s.message == "Use concrete grade C35/45 (from C30/37)"


def test_grade_suggestions_stop_at_c40_50() -> None:
    case = replace(
        FAILING_SHEAR["VEd > VRd,max"], materials=EC2ShearMaterials(fck_MPa=40.0, fywk_MPa=500.0)
    )
    assert all(s.field != "fck_MPa" for s in suggest_shear_fixes(case))


def test_bar_suggestion_uses_the_bar_mark() -> None:
    case, _ = FAILING_SECTIONS["bond cover, smaller bars"]
    h_inputs = replace(case.inputs, bar_mark="H")  # type: ignore[type-var]
    s = suggest_section_fixes(replace(case, inputs=h_inputs))[0]
    assert s.field == "tension_bars"
    assert str(s.proposed_value).count("H") == 1
    assert "H" in s.message and "Y" not in str(s.proposed_value)


def test_no_bs8110_terms_in_messages() -> None:
    cases = [c for c, _ in FAILING_SECTIONS.values()]
    messages = [s.message for c in cases for s in suggest_section_fixes(c)]
    messages += [s.message for c in FAILING_SHEAR.values() for s in suggest_shear_fixes(c)]
    for message in messages:
        assert "fcu" not in message and "BS 8110" not in message


# --- exceptions and passing designs ---------------------------------------------------


def test_link_cover_failure_is_a_documented_exception() -> None:
    case = _section_case(
        250.0, inputs=EC2DetailingInputs(cover_mm=15.0, link_diameter_mm=8.0, aggregate_mm=20.0)
    )
    result = case.design(case)
    assert result.status == "fail"
    assert suggest_section_fixes(case) == ()
    link = next(s for s in result.steps if s.id.endswith(".cover_link"))
    assert "increase cover to ≥ 20 mm" in link.substituted


def test_passing_designs_get_no_suggestion() -> None:
    assert suggest_section_fixes(_section_case(250.0)) == ()
    assert suggest_shear_fixes(_shear_case(250.0)) == ()


# --- self-weight re-analysis with the EC2 code ----------------------------------------


def test_depth_suggestion_reanalysed_with_ec2_self_weight() -> None:
    # 9 m simply supported, gk 7 (incl. current self-weight), qk 3 kN/m, 25 kN/m³.
    # UK NA single span: 1.35 Gk + 1.5 Qk. Suggested h adds 0.3 × Δh × 25 to Gk:
    # M = (1.35 (7 + w) + 1.5 × 3) × 9² / 8.
    model = BeamModel(
        spans_mm=(9000.0,), supports=(SupportType.PINNED, SupportType.PINNED), ei_N_mm2=1e12
    )
    dead = LoadCase("dead", (model.udl(0, kn_per_m_to_n_per_mm(7.0)),))
    imposed = LoadCase("imposed", (model.udl(0, kn_per_m_to_n_per_mm(3.0)),))
    loading = BeamLoading(model, dead, imposed, concrete_unit_weight_kN_per_m3=25.0, span_index=0)
    moment_kNm = (1.35 * 7.0 + 1.5 * 3.0) * 81 / 8
    case = replace(
        _section_case(moment_kNm, BeamSection(300.0, 400.0, 340.0, 50.0), span_mm=9000.0),
        loading=loading,
    )
    s = next(s for s in suggest_section_fixes(case) if s.field == "h_mm")
    w = 0.3 * (float(s.proposed_value) - 400.0) / 1000 * 25.0
    expected = (1.35 * (7.0 + w) + 1.5 * 3.0) * 81 / 8
    assert f"added self-weight {w:.2f} kN/m" in s.message
    assert f"M = {expected:.1f} kN·m" in s.message


# --- design-function guards -----------------------------------------------------------


def test_ec2_designer_rejects_bs8110_materials() -> None:
    case = replace(_section_case(250.0), materials=BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0))
    with pytest.raises(DesignInputError, match="materials"):
        case.design(case)


def test_ec2_designer_rejects_a_bs8110_support_literal() -> None:
    case = _section_case(250.0, support="continuous")
    with pytest.raises(DesignInputError, match="EC2 support"):
        case.design(case)


def test_bs8110_designer_rejects_an_ec2_case() -> None:
    case = replace(_section_case(250.0), design=design_section_case)
    with pytest.raises(DesignInputError):
        case.design(case)


def test_ec2_shear_designer_rejects_another_code() -> None:
    case = replace(_shear_case(250.0), code=BS8110())
    with pytest.raises(DesignInputError, match="code"):
        case.design(case)


def test_section_designer_binds_the_ratio() -> None:
    # Same case, different ratio: σs scales with it
    case, _ = FAILING_SECTIONS["crack control"]
    low = replace(case, design=section_designer(0.3))
    sigma = [
        next(s.value for s in c.design(c).steps if s.id.endswith(".sigma_s")) for c in (case, low)
    ]
    assert isinstance(sigma[0], float) and isinstance(sigma[1], float)
    assert sigma[1] == pytest.approx(sigma[0] * 0.3 / 0.65, rel=1e-9)
