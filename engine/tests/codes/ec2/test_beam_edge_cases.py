"""EC2 beam edge cases (spec 07 step 3c, unit 2.9), following spec 04's list.

Each case runs the EC2 section design (flexure → bars → deflection) or shear design and
checks which check governs. Verified suggestions for the failing cases are in
`tests/design/test_suggestions_ec2.py`. Inputs are chosen by hand so that one check
governs; the values asserted come from the step relations stated in the comments.
"""

import pytest

from engine.codes.ec2 import EC2
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_deflection import EC2Support
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.beam_section import EC2SectionDesign, design_section
from engine.codes.ec2.beam_shear import EC2ShearMaterials, design_shear
from engine.design.beam_geometry import BeamSection, Face, Flange, Links
from engine.detailing.bars import BarArrangement

REL = 1e-3
UK = EC2()
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
INPUTS = EC2DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0)
COVER_40 = EC2DetailingInputs(cover_mm=40.0, link_diameter_mm=10.0, aggregate_mm=20.0)


def _design(
    moment_kNm: float,
    section: BeamSection = FOUNDER,
    *,
    face: Face = "sagging",
    support: EC2Support = "simply_supported",
    span_mm: float = 6000.0,
    inputs: EC2DetailingInputs = INPUTS,
    ratio: float = 0.6,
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
        quasi_permanent_ratio=ratio,
        code=UK,
        tension_bars=tension_bars,
    )


def _failing(result: EC2SectionDesign) -> list[str]:
    return [s.id.rsplit(".", 1)[1] for s in result.steps if s.check and s.check.status == "fail"]


def _step_value(result: EC2SectionDesign, key: str) -> float | str:
    return next(s for s in result.steps if s.id.endswith(f".{key}")).value


def test_minimum_steel_governs() -> None:
    # M 20: As from flexure < As,min = 0.26 × 2.8965 / 500 × 300 × 550 = 248.5
    r = _design(20.0)
    assert r.flexure.as_req_mm2 is not None and r.flexure.as_req_mm2 < 248.5
    assert r.detailing is not None
    assert r.detailing.as_design_mm2 == pytest.approx(248.517, rel=REL)
    assert r.status == "pass"


def test_maximum_steel_exceeded() -> None:
    # 600 × 300, d 240: 0.04 Ac = 7200; M 550 needs 6Y40 = 7540 (and As2 bars)
    r = _design(550.0, BeamSection(600.0, 300.0, 240.0, 60.0), span_mm=2000.0, inputs=COVER_40)
    assert r.detailing is not None and r.detailing.tension_bars == BarArrangement(6, 40.0)
    assert "as_max" in _failing(r)
    assert r.status == "fail"


def test_compression_steel_when_k_above_k_prime() -> None:
    # M 500: K = 500e6 / (300 × 550² × 30) = 0.1837 > K' 0.1673 → As2 > 0, compression
    # bars chosen, ρ' enters Expr. (7.16b)
    r = _design(500.0, inputs=COVER_40)
    assert r.flexure.as2_req_mm2 > 0
    assert r.detailing is not None and r.detailing.compression_bars is not None
    assert r.deflection is not None
    assert any(s.id.endswith(".rho2") for s in r.deflection.steps)
    assert r.status == "pass"


def test_shear_above_vrd_max_stops_the_design() -> None:
    # VRd,max(cot θ = 1) = 300 × 495 × 0.528 × 20 / 2 = 784.08 kN < 800
    r = design_shear(
        element_id="B1",
        location="supportA",
        section=FOUNDER,
        materials=EC2ShearMaterials(fck_MPa=30.0, fywk_MPa=500.0),
        links=Links(diameter_mm=10.0, legs=2, cover_mm=30.0),
        shear_N=800e3,
        as_provided_mm2=1473.0,
        code=UK,
    )
    assert r.status == "fail"
    assert r.v_rd_max_N == pytest.approx(784.08e3, rel=REL)
    assert r.s_prov_mm is None


def test_deflection_fails_for_a_long_shallow_span() -> None:
    r = _design(150.0, BeamSection(300.0, 400.0, 340.0, 50.0), span_mm=9000.0)
    assert _failing(r) == ["actual"]
    assert r.deflection is not None
    assert r.deflection.actual_ratio == pytest.approx(9000 / 340)


def test_very_short_span_passes() -> None:
    r = _design(250.0, span_mm=500.0)
    assert r.deflection is not None and r.deflection.actual_ratio == pytest.approx(500 / 550)
    assert r.status == "pass"


def test_cantilever_deflection_fails() -> None:
    # K 0.4: a 3 m cantilever 450 deep fails span/depth
    r = _design(
        150.0,
        BeamSection(300.0, 450.0, 390.0, 50.0),
        face="hogging",
        support="cantilever",
        span_mm=3000.0,
    )
    assert _failing(r) == ["actual"]
    assert r.deflection is not None
    assert r.deflection.steps[0].id.endswith("deflection.span1.K")
    assert r.deflection.steps[0].value == 0.4


def test_cantilever_over_7_m_gets_the_calculate_note() -> None:
    r = _design(
        50.0,
        BeamSection(300.0, 900.0, 850.0, 50.0),
        face="hogging",
        support="cantilever",
        span_mm=8000.0,
    )
    assert _step_value(r, "cantilever_long") == "calculate deflection"


def test_flanged_web_above_k_prime_fails() -> None:
    # Kw = (900 - 255) e6 / (300 × 550² × 30) = 0.2369 > K'
    r = _design(900.0, BeamSection(300.0, 600.0, 550.0, 50.0, Flange(600.0, 100.0)))
    assert _failing(r) == ["Kw"]
    assert r.detailing is None


def test_no_bars_fit() -> None:
    r = _design(1200.0)
    assert r.detailing is not None and r.detailing.tension_bars is None
    assert "as_prov" in _failing(r)
    assert r.deflection is None


def test_crack_control_fails_with_the_engineer_bars() -> None:
    # b 600: 3Y25 c/c (520 - 75)/2 + 25 = 247.5 > smax at σs (ratio 0.65)
    r = _design(
        250.0,
        BeamSection(600.0, 600.0, 550.0, 50.0),
        ratio=0.65,
        tension_bars=BarArrangement(3, 25.0),
    )
    assert _failing(r) == ["spacing_crack"]
    assert _step_value(r, "spacing_crack") == pytest.approx(247.5)


def test_bond_cover_fails_with_large_engineer_bars() -> None:
    # c 22 + φlink 8 = 30 < 25 + 10
    r = _design(
        250.0,
        inputs=EC2DetailingInputs(cover_mm=22.0, link_diameter_mm=8.0, aggregate_mm=20.0),
        tension_bars=BarArrangement(3, 25.0),
    )
    assert _failing(r) == ["cover_bond"]
    bond = next(s for s in r.steps if s.id.endswith(".cover_bond"))
    assert "increase cover to ≥ 27 mm or use smaller bars" in bond.substituted


def test_link_cover_fails_and_states_the_cover_needed() -> None:
    # c 15 < max(8, 10) + 10 = 20
    r = _design(
        250.0, inputs=EC2DetailingInputs(cover_mm=15.0, link_diameter_mm=8.0, aggregate_mm=20.0)
    )
    assert "cover_link" in _failing(r)
    link = next(s for s in r.steps if s.id.endswith(".cover_link"))
    assert "increase cover to ≥ 20 mm" in link.substituted


def test_y32_bars_need_more_than_the_default_cover() -> None:
    # Δcdev 10: c + φlink = 30 + 10 = 40 < 32 + 10 (bar selection does not avoid it)
    r = _design(250.0, tension_bars=BarArrangement(2, 32.0))
    assert _failing(r) == ["cover_bond"]
