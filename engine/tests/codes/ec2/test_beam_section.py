"""EN 1992-1-1 beam section design: flexure → bars → deflection (spec 07 step 3b, unit 2.9).

Built on the founder hand checks: flexure (2026-11-14: b 300, d 550, fck 30, fyk 500,
M 250 kN·m, UK NA: As 1147), detailing (2026-11-15: 4Y20 = 1257) and deflection
(2026-11-15: L 6 m simply supported, allowable 22.44 with As,req 1147 and As,prov 1473).
"""

import pytest

from engine.calc_trace import DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.ec2 import EC2
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_deflection import EC2Support
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.beam_section import EC2SectionDesign, design_section
from engine.design.beam_geometry import BeamSection, Face, Flange
from engine.detailing.bars import BarArrangement

REL = 1e-3
UK = EC2()
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
INPUTS = EC2DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0)
T_600 = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(600.0, 100.0))


def _design(
    section: BeamSection = FOUNDER,
    moment_kNm: float = 250.0,
    *,
    face: Face = "sagging",
    support: EC2Support = "simply_supported",
    span_mm: float = 6000.0,
    inputs: EC2DetailingInputs = INPUTS,
    tension_bars: BarArrangement | None = None,
) -> EC2SectionDesign:
    return design_section(
        element_id="B1",
        location="span1",
        face=face,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=C30_500,
        inputs=inputs,
        moment_Nmm=moment_kNm * 1e6,
        quasi_permanent_ratio=0.6,
        code=UK,
        tension_bars=tension_bars,
        governing_case="all spans loaded",
    )


def test_founder_beam_end_to_end() -> None:
    r = _design(tension_bars=BarArrangement(4, 20.0))  # the founder hand check's bars
    assert r.flexure.as_req_mm2 == pytest.approx(1147.5, rel=REL)
    assert r.detailing is not None and r.detailing.tension_bars == BarArrangement(4, 20.0)
    assert r.utilisation is not None
    assert r.utilisation.value == pytest.approx(1147.5 / 1256.64, rel=REL)
    assert r.deflection is not None
    # ρ = 1147.5 / 165 000, 310/σs = 1256.64 / 1147.5 (Expr. 7.17)
    assert r.deflection.steel_factor == pytest.approx(1256.64 / 1147.5, rel=REL)
    assert r.status == "pass"
    assert "all spans loaded" in r.steps[0].formula


def test_deflection_receives_the_engineer_bars() -> None:
    # 3Y25 = 1473 gives the founder deflection hand check: 310/σs 1.284, allowable 22.44
    r = _design(tension_bars=BarArrangement(3, 25.0))
    assert r.deflection is not None
    assert r.deflection.steel_factor == pytest.approx(1472.6 / 1147.5, rel=REL)
    assert r.deflection.allowable_ratio == pytest.approx(22.44, rel=0.005)


def test_hogging_support_of_a_span_skips_deflection() -> None:
    r = _design(face="hogging", support="end_span")
    assert r.detailing is not None and r.deflection is None


def test_cantilever_support_checks_deflection_in_hogging() -> None:
    r = _design(face="hogging", support="cantilever", span_mm=2000.0)
    assert r.deflection is not None
    assert r.deflection.steps[0].value == 0.4


def test_cantilever_sagging_section_skips_deflection() -> None:
    assert _design(support="cantilever", span_mm=2000.0).deflection is None


def test_flexure_failure_stops_detailing() -> None:
    r = _design(T_600, 900.0)  # Kw 0.2369 > K' (see test_beam_flexure)
    assert r.flexure.as_req_mm2 is None
    assert r.detailing is None and r.deflection is None and r.utilisation is None
    assert r.status == "fail"


def test_no_bars_fit_skips_deflection_and_utilisation() -> None:
    narrow = BeamSection(b_mm=200.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
    r = _design(narrow, 600.0)  # As 2912 > 2Y40 = 2513, the most that fits in 120 mm
    assert r.detailing is not None and r.detailing.tension_bars is None
    assert r.deflection is None and r.utilisation is None
    assert r.status == "fail"


def test_compression_steel_reaches_deflection() -> None:
    # M 500 on the founder section: K > K', As2 > 0 → ρ' step in deflection. Cover 40:
    # bond cover allows the Y40 tension bars (φ ≤ 40 + 10 - 10)
    inputs = EC2DetailingInputs(cover_mm=40.0, link_diameter_mm=10.0, aggregate_mm=20.0)
    r = _design(moment_kNm=500.0, inputs=inputs)
    assert r.flexure.as2_req_mm2 > 0
    assert r.deflection is not None
    assert any(s.id.endswith(".rho2") for s in r.deflection.steps)


def test_only_strength_check_is_flexural_utilisation() -> None:
    strength = [s.id for s in _design().steps if s.check and s.check.strength]
    assert strength == ["beam.B1.flexure.span1.utilisation"]


def test_step_order_and_unique_ids() -> None:
    r = _design()
    groups = [s.group for s in r.steps]
    assert groups.index("detailing") > groups.index("flexure")
    assert groups.index("deflection") > groups.index("detailing")
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))


def test_bar_mark_flows_through() -> None:
    inputs = EC2DetailingInputs(
        cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, bar_mark="H"
    )
    steps = {s.id.rsplit(".", 1)[1]: s for s in _design(inputs=inputs).steps}
    assert steps["bars"].value == "3H25"


def test_schema_round_trip() -> None:
    result = DesignResult.from_steps(_design().steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result
