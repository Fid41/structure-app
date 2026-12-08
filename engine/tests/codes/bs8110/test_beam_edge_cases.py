"""BS 8110-1 beam edge cases through the full section design (spec 04 step 3, unit 2.5b).

Flexure → bar selection → deflection (`design_section`), plus shear above vmax. The
behaviour is checked here; the numbers are verified in the per-check test files.
"""

from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep
from engine.codes.bs8110 import BS8110
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, Flange
from engine.codes.bs8110.beam_deflection import SupportCondition
from engine.codes.bs8110.beam_detailing import DetailingInputs
from engine.codes.bs8110.beam_section import SectionDesign, design_section
from engine.codes.bs8110.beam_shear import Links, ShearMaterials, design_shear
from engine.detailing.bars import BarArrangement

AMD3 = BS8110()
SECTION = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
C30 = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)
INPUTS = DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, exposure="mild")
# Hand calcs made when Y10 main bars were allowed keep that setting (default now Y12).
Y10_INPUTS = replace(INPUTS, min_main_bar_mm=10.0)


def _design(
    moment_kNm: float,
    *,
    section: BeamSection = SECTION,
    face: Face = "sagging",
    support: SupportCondition = "simply_supported",
    span_mm: float = 6000.0,
    inputs: DetailingInputs = INPUTS,
) -> SectionDesign:
    return design_section(
        element_id="B1",
        location="s1",
        face=face,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=C30,
        inputs=inputs,
        moment_Nmm=moment_kNm * 1e6,
        code=AMD3,
    )


def _failing(steps: tuple[CalcStep, ...]) -> list[str]:
    return [s.id.rsplit(".", 1)[1] for s in steps if s.check and s.check.status == "fail"]


def test_minimum_steel_governs() -> None:
    # M 20 kN·m: As 97.5 < As,min 234 → 3Y10; deflection uses As,req = As from flexure 97.47
    # (Table 3.10 definition; founder 2026-12-08, was As,min 234).
    r = _design(20.0, inputs=Y10_INPUTS)
    assert r.flexure.as_req_mm2 == pytest.approx(97.466, rel=1e-3)
    assert r.detailing is not None and r.detailing.tension_bars == BarArrangement(3, 10.0)
    assert r.deflection is not None
    fs = next(s for s in r.deflection.steps if s.id.endswith(".fs"))
    assert "97.47" in fs.substituted
    assert r.status == "pass"


def test_maximum_steel_exceeded() -> None:
    # b 600, h 300, d 240, M 600 kN·m: doubly reinforced, As 8256 → 7Y40 (8796) and
    # As' 7016 → 6Y40 (7540), both above 4 % × 180000 = 7200.
    r = _design(600.0, section=BeamSection(600.0, 300.0, 240.0, 60.0))
    assert r.detailing is not None
    assert {"as_max", "as2_max"} <= set(_failing(r.steps))
    assert r.status == "fail"


def test_k_above_k_prime_selects_compression_bars_and_feeds_mfc() -> None:
    # M 450 kN·m: K = 450e6/(300 × 540² × 30) = 0.1715 > 0.156 → As' 207 < 360 min → 4Y12
    # (452.4, fewest bars within 1.2 × 392.7 of 5Y10).
    r = _design(450.0, inputs=Y10_INPUTS)
    assert r.flexure.as2_req_mm2 > 0
    assert r.detailing is not None
    assert r.detailing.compression_bars == BarArrangement(4, 12.0)
    assert r.deflection is not None and r.deflection.mf_compression is not None
    assert r.deflection.mf_compression > 1.0
    assert r.status == "pass"


def test_shear_above_vmax() -> None:
    # vmax = min(0.8√30, 5) = 4.38; V 800 kN → v = 800e3/(300 × 540) = 4.94 → fail.
    r = design_shear(
        element_id="B1",
        location="supportA",
        section=SECTION,
        materials=ShearMaterials(fcu_MPa=30.0, fyv_MPa=460.0),
        links=Links(diameter_mm=10.0, legs=2, cover_mm=30.0),
        shear_N=800e3,
        as_provided_mm2=942.0,
        code=AMD3,
    )
    assert _failing(r.steps) == ["vmax"]
    assert r.vc_MPa is None and r.status == "fail"


def test_deflection_failure() -> None:
    # b 300, h 400, d 340, L 9 m, M 150 kN·m: L/d 26.5 > allowable 17.6.
    r = _design(150.0, section=BeamSection(300.0, 400.0, 340.0, 50.0), span_mm=9000.0)
    assert _failing(r.steps) == ["actual"]
    assert r.status == "fail"


def test_very_short_span() -> None:
    r = _design(5.0, span_mm=500.0)
    assert r.deflection is not None
    assert r.deflection.actual_ratio == pytest.approx(500 / 540)
    assert r.status == "pass"


def test_cantilever_checks_deflection_at_the_support() -> None:
    r = _design(150.0, face="hogging", support="cantilever", span_mm=2000.0)
    assert r.deflection is not None and r.deflection.basic_ratio == 7.0
    assert r.status == "pass"


def test_cantilever_over_10_m_fails() -> None:
    r = _design(150.0, face="hogging", support="cantilever", span_mm=11_000.0)
    assert "span_limit" in _failing(r.steps)


def test_sections_that_do_not_govern_deflection() -> None:
    assert _design(10.0, support="cantilever").deflection is None  # sagging on a cantilever
    assert _design(150.0, face="hogging", support="continuous").deflection is None


def test_flexure_failure_stops_detailing() -> None:
    # hf 150 ≥ 0.45d = 135 with M above the flange capacity → no As, no detailing.
    section = BeamSection(200.0, 350.0, 300.0, 40.0, Flange(bf_mm=600.0, hf_mm=150.0))
    r = _design(300.0, section=section)
    assert r.flexure.as_req_mm2 is None
    assert r.detailing is None and r.deflection is None
    assert r.status == "fail"


def test_no_bars_fit_skips_deflection() -> None:
    # b 300, d 540, M 1200 kN·m: As far beyond one layer, and the layer gap 10 mm is below
    # 2 hagg / 3 = 13.3 mm, so no second layer either → as_prov fails, no deflection.
    r = _design(1200.0, inputs=replace(INPUTS, layer_gap_mm=10.0))
    assert r.detailing is not None and r.detailing.tension_bars is None
    assert r.deflection is None
    assert "as_prov" in _failing(r.steps)


def test_steps_are_in_group_order_with_unique_ids() -> None:
    r = _design(450.0)
    groups = [s.group for s in r.steps]
    assert groups == sorted(groups, key=["flexure", "detailing", "deflection"].index)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
