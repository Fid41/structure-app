"""EN 1992-1-1 beam shear (spec 07 step 2, unit 2.9).

Two independent sources per case (spec 04 §6, founder rule):

- Designed links: founder hand check (2026-11-15, UK NA), b 300, d 550, fck 30, fywk 500,
  Asl 1473 (3Y25), Y10 2 legs, VEd 250 kN: ρl 0.00893, k 1.603, VRd,c 94.9 kN,
  VRd,max(cot θ 2.5) 540.7 kN (fcd = 20, αcc 1.0), cot θ 2.5, Asw/s 0.465 mm²/mm, s 338,
  provide @ 325.
  Structville, "Comparison of shear design procedures according to EC2 and BS 8110-1:1997"
  (2017), support A: b 400, d 543, Asl 4825, fck 35, fyk 460, VEd 500.46 kN: k 1.606,
  ρl 0.022 → 0.02, vmin 0.421, VRd,c 172.511 kN, cot θ 2.5, Asw/s 1.0235 (page uses
  0.87fyk = 400.2; engine fyk/1.15 = 400.0), ρw,min 0.001028, (Asw/s)min 0.411,
  0.75d 407.25, X10 @ 150 (2 × 78.5 / 150 = 1.0467). Re-checked by hand: k 1.6069,
  VRd,c 172.61 (page k 1.606). The page's VRd,max 689.83 kN uses fcd = 0.85 fck/γc, the
  conservative value UK NA cl. 3.1.6(1)P permits for all phenomena; the engine uses
  αcc = 1.0 ("other phenomena", founder), giving 689.83 / 0.85 = 811.6 kN (checked below
  as that ratio). cot θ = 2.5 either way.
- Minimum links: founder hand check, same beam, VEd 80 kN < VRd,c: (Asw/s)min 0.263,
  s 597 → capped 0.75d 412.5 → provide @ 400. Structville gives (Asw/s)min and 0.75d.
- Other cases: independent hand calculations (0.1 %), values in the comments.
"""

import math

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.base import GammaMPurpose
from engine.codes.ec2 import EC2, EC2NationalAnnex
from engine.codes.ec2.beam_shear import EC2ShearMaterials, EC2ShearResult, design_shear
from engine.design import DesignInputError
from engine.design.beam_geometry import BeamSection, Flange, Links

REL = 1e-3
HAND_REL = 0.005  # founder hand check, 3 s.f.
PUBLISHED_REL = 0.02
UK = EC2()
CEN = EC2(CodeSettings(edition=EC2NationalAnnex.CEN.value))
C30_500 = EC2ShearMaterials(fck_MPa=30.0, fywk_MPa=500.0)
Y10_2 = Links(diameter_mm=10.0, legs=2, cover_mm=30.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
STRUCTVILLE = BeamSection(b_mm=400.0, h_mm=600.0, d_mm=543.0, d2_mm=50.0)


def _design(
    section: BeamSection = FOUNDER,
    shear_kN: float = 250.0,
    *,
    as_mm2: float = 1473.0,
    materials: EC2ShearMaterials = C30_500,
    links: Links = Y10_2,
    code: EC2 = UK,
) -> EC2ShearResult:
    return design_shear(
        element_id="B1",
        location="span1",
        section=section,
        materials=materials,
        links=links,
        shear_N=shear_kN * 1e3,
        as_provided_mm2=as_mm2,
        code=code,
    )


def _steps(result: EC2ShearResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: EC2ShearResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


def _structville() -> EC2ShearResult:
    return _design(
        STRUCTVILLE,
        500.46,
        as_mm2=4825.0,
        materials=EC2ShearMaterials(fck_MPa=35.0, fywk_MPa=460.0),
    )


# --- founder hand checks --------------------------------------------------------------


def test_founder_designed_links() -> None:
    r = _design()
    assert _value(r, "rho_l") == pytest.approx(0.00893, rel=HAND_REL)
    assert _value(r, "k") == pytest.approx(1.603, rel=HAND_REL)
    assert _value(r, "v_rd_c") == pytest.approx(94.9, rel=HAND_REL)
    assert _value(r, "fcd") == pytest.approx(20.0, rel=REL)
    assert _value(r, "v_rd_max") == pytest.approx(540.7, rel=HAND_REL)
    assert r.cot_theta == pytest.approx(2.5, rel=REL)
    assert _steps(r)["regime"].value == "designed"
    assert r.asw_s_req_mm2_per_mm == pytest.approx(0.465, rel=HAND_REL)
    assert r.s_mm == pytest.approx(338.0, rel=HAND_REL)
    assert r.s_prov_mm == 325.0
    assert r.status == "pass"


def test_founder_minimum_links() -> None:
    r = _design(shear_kN=80.0)
    assert _steps(r)["regime"].value == "minimum links"
    assert "asw_s_strength" not in _steps(r)
    assert r.asw_s_req_mm2_per_mm == pytest.approx(0.263, rel=HAND_REL)
    assert _value(r, "s_calc") == pytest.approx(597.0, rel=HAND_REL)
    assert _value(r, "sl_max") == pytest.approx(412.5, rel=REL)
    assert r.s_mm == pytest.approx(412.5, rel=REL)
    assert r.s_prov_mm == 400.0
    assert r.status == "pass"


# --- Structville (published) ----------------------------------------------------------


def test_published_structville_designed_links() -> None:
    r = _structville()
    assert _value(r, "k") == pytest.approx(1.606, rel=PUBLISHED_REL)
    assert _value(r, "rho_l") == pytest.approx(0.02, rel=REL)  # capped from 0.022
    assert _value(r, "v_min") == pytest.approx(0.421, rel=PUBLISHED_REL)
    assert _value(r, "v_rd_c") == pytest.approx(172.511, rel=PUBLISHED_REL)
    assert _value(r, "z") == pytest.approx(0.9 * 543, rel=REL)
    assert _value(r, "nu1") == pytest.approx(0.516, rel=REL)
    assert r.cot_theta == pytest.approx(2.5, rel=REL)
    assert _value(r, "asw_s_strength") == pytest.approx(1.0235, rel=PUBLISHED_REL)
    assert _value(r, "rho_w_min") == pytest.approx(0.001028, rel=PUBLISHED_REL)
    assert _value(r, "asw_s_min") == pytest.approx(0.411, rel=PUBLISHED_REL)
    assert _value(r, "sl_max") == pytest.approx(407.25, rel=REL)
    assert r.s_prov_mm == 150.0
    assert _value(r, "asw_s_prov") == pytest.approx(1.0467, rel=PUBLISHED_REL)
    assert r.status == "pass"


def test_structville_vrd_max_differs_only_by_alpha_cc() -> None:
    # Page: 689.83 kN with fcd = 0.85 × 35 / 1.5 (UK NA permits 0.85 conservatively for
    # all phenomena). Engine: αcc = 1.0 for shear (UK NA "other phenomena") → ÷ 0.85.
    assert _value(_structville(), "v_rd_max") == pytest.approx(689.83 / 0.85, rel=REL)


# --- hand calculations ----------------------------------------------------------------


def test_vmin_governs_with_little_tension_steel() -> None:
    # As 100: ρl 0.000606, CRd,c k (100 ρl fck)^(1/3) = 0.12 × 1.6030 × 1.8182^(1/3) = 0.2347
    # < vmin = 0.035 × 1.6030^1.5 × √30 = 0.3891 → VRd,c = 0.3891 × 300 × 550 = 64.20 kN
    r = _design(shear_kN=50.0, as_mm2=100.0)
    assert _value(r, "v_min") == pytest.approx(0.3891, rel=REL)
    assert _value(r, "v_rd_c") == pytest.approx(64.20, rel=REL)


def test_size_factor_capped_at_two() -> None:
    # d 150: 1 + √(200/150) = 2.155 → 2.0
    shallow = BeamSection(b_mm=300.0, h_mm=200.0, d_mm=150.0, d2_mm=40.0)
    r = _design(shallow, 20.0, as_mm2=400.0)
    assert _value(r, "k") == 2.0


def test_strut_angle_between_limits() -> None:
    # VEd 650: bw z ν1 fcd = 300 × 495 × 0.528 × 20 = 1 568 160 N; sin 2θ = 650 000 / 784 080
    # = 0.82900, θ = 27.998°, cot θ = 1.8809; VRd,max(θ) = VEd;
    # Asw/s = 650 000 / (495 × 434.78 × 1.8809) = 1.6057
    r = _design(shear_kN=650.0)
    assert r.cot_theta == pytest.approx(1.8809, rel=REL)
    assert _value(r, "v_rd_max") == pytest.approx(650.0, rel=REL)
    assert r.asw_s_req_mm2_per_mm == pytest.approx(1.6057, rel=REL)


def test_strut_angle_clamped_at_2_5() -> None:
    # VEd 540: below VRd,max(cot 2.5) = 540.74 → cot θ stays 2.5
    assert _design(shear_kN=540.0).cot_theta == 2.5


def test_crushing_above_vrd_max_stops_the_design() -> None:
    # VRd,max(cot 1) = 1 568 160 / 2 = 784.08 kN < 800
    r = _design(shear_kN=800.0)
    assert _value(r, "v_rd_max_45") == pytest.approx(784.08, rel=REL)
    assert _steps(r)["v_rd_max_45"].check is not None
    assert r.status == "fail"
    assert r.cot_theta is None and r.asw_s_req_mm2_per_mm is None and r.s_prov_mm is None
    assert list(_steps(r))[-1] == "v_rd_max_45"


def test_zero_shear_gives_minimum_links() -> None:
    r = _design(shear_kN=0.0)
    assert _steps(r)["regime"].value == "minimum links"
    assert r.cot_theta == 2.5
    assert r.s_prov_mm == 400.0
    assert r.status == "pass"


def test_spacing_below_25_mm_fails_without_utilisation() -> None:
    # bw 600, d 550, C50: ν1 0.48, fcd 33.33, bw z ν1 fcd = 4 752 000 N; VEd 2300:
    # sin 2θ = 0.9680, cot θ 1.2932, Asw/s = 2 300 000 / (495 × 434.78 × 1.2932) = 8.264;
    # Y6 2 legs 56.55 → s 6.84 → provided 0 < 25 fails
    wide = BeamSection(b_mm=600.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
    r = _design(
        wide,
        2300.0,
        as_mm2=6000.0,
        materials=EC2ShearMaterials(fck_MPa=50.0, fywk_MPa=500.0),
        links=Links(diameter_mm=6.0, legs=2, cover_mm=30.0),
    )
    assert r.asw_s_req_mm2_per_mm == pytest.approx(8.264, rel=REL)
    assert r.s_prov_mm == 0.0
    s_prov = _steps(r)["s_prov"].check
    assert s_prov is not None and s_prov.status == "fail"
    assert "utilisation" not in _steps(r)
    assert r.status == "fail"


def test_lateral_leg_spacing_capped_at_600() -> None:
    # d 900: 0.75d = 675 → st,max 600. bw 800, cover 30, Y10: 2 legs (800 - 60 - 10) = 730
    # fails; 3 legs 365 passes
    deep = BeamSection(b_mm=800.0, h_mm=1000.0, d_mm=900.0, d2_mm=50.0)
    two = _steps(_design(deep, 300.0, as_mm2=3000.0))["lateral"]
    assert two.value == pytest.approx(730.0, rel=REL)
    assert two.check is not None and two.check.limit == 600.0 and two.check.status == "fail"
    three = _steps(
        _design(deep, 300.0, as_mm2=3000.0, links=Links(diameter_mm=10.0, legs=3, cover_mm=30.0))
    )["lateral"]
    assert three.value == pytest.approx(365.0, rel=REL)
    assert three.check is not None and three.check.status == "pass"


def test_lateral_leg_spacing_limit_is_0_75d_below_800_mm() -> None:
    lateral = _steps(_design())["lateral"]
    assert lateral.check is not None and lateral.check.limit == pytest.approx(412.5, rel=REL)


def test_flanged_section_uses_web_width() -> None:
    flanged = BeamSection(
        b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(bf_mm=1000.0, hf_mm=150.0)
    )
    assert _value(_design(flanged), "v_rd_c") == pytest.approx(_value(_design(), "v_rd_c"))
    assert _design(flanged).asw_s_req_mm2_per_mm == pytest.approx(_design().asw_s_req_mm2_per_mm)


def test_cen_gives_the_same_numbers_and_prints_its_annex() -> None:
    uk, cen = _design(), _design(code=CEN)
    assert [s.value for s in uk.steps] == [s.value for s in cen.steps]
    assert all("UK NA" in s.clause for s in uk.steps)
    assert all("UK NA" not in s.clause for s in cen.steps)


def test_steel_strength_uses_gamma_s() -> None:
    gamma_s = UK.gamma_m(GammaMPurpose.STEEL)
    assert _value(_design(), "fywd") == pytest.approx(500 / gamma_s, rel=REL)


# --- trace shape ----------------------------------------------------------------------


def test_strength_checks_are_the_strut_and_link_utilisation() -> None:
    strength = {k for k, s in _steps(_design()).items() if s.check and s.check.strength}
    assert strength == {"v_rd_max_45", "utilisation"}


def test_utilisation_is_required_over_provided() -> None:
    r = _design()
    provided = 2 * math.pi * 25 / 325  # 2 × π × 10² / 4 / 325
    assert _value(r, "asw_s_prov") == pytest.approx(provided, rel=REL)
    assert _value(r, "utilisation") == pytest.approx(0.4646 / provided, rel=REL)


@pytest.mark.parametrize("shear_kN", [0.0, 80.0, 250.0, 650.0, 800.0])
def test_every_step_has_clause_group_and_unique_id(shear_kN: float) -> None:
    r = _design(shear_kN=shear_kN)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "shear"
        assert s.id.startswith("beam.B1.shear.span1.")
        assert "EN 1992-1-1" in s.clause


def test_no_bs8110_terms() -> None:
    for s in [*_design().steps, *_design(shear_kN=800.0).steps]:
        text = " ".join([s.title, s.clause, s.formula, s.substituted])
        for term in ("fcu", "fyv", "γms", "0.87", "0.95", "BS 8110", "vc ", "Asv"):
            assert term not in text, (term, s.id)


def test_schema_round_trip() -> None:
    result = DesignResult.from_steps(_design().steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- input validation -----------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"element_id": " "},
        {"location": "span 1"},
        {"shear_N": -1.0},
        {"shear_N": math.inf},
        {"as_provided_mm2": 0.0},
        {"links": Links(diameter_mm=10.0, legs=2, cover_mm=150.0)},
    ],
)
def test_invalid_inputs_raise(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {
        "element_id": "B1",
        "location": "span1",
        "section": FOUNDER,
        "materials": C30_500,
        "links": Y10_2,
        "shear_N": 100e3,
        "as_provided_mm2": 1473.0,
        "code": UK,
    }
    args.update(kwargs)
    with pytest.raises(DesignInputError):
        design_shear(**args)  # type: ignore[arg-type]


def test_materials_validation() -> None:
    with pytest.raises(DesignInputError, match="C50/60"):
        EC2ShearMaterials(fck_MPa=55.0, fywk_MPa=500.0)
    with pytest.raises(DesignInputError):
        EC2ShearMaterials(fck_MPa=30.0, fywk_MPa=0.0)
    with pytest.raises(DesignInputError):
        Links(diameter_mm=10.0, legs=1, cover_mm=30.0)


def test_published_jrc_t_beam_support_a() -> None:
    """JRC report EUR 26566 EN (2014), "Eurocode 2: Background & Applications - Design of
    Concrete Buildings - Worked Examples", Ch. 3, pp. 59-60, T-beam axis 2 at support A: bw 250,
    d 372, C25/30, B500, As 565 mm² (5φ12), VEd,red 115.52 kN at d from the support, CEN values.
    Report: VRd,c 47.90 kN, Asw/s 317 mm²/m at cot θ 2.5, (Asw/s)min 200 mm²/m, sl,max 279 mm,
    VRd,max 259.8 kN, φ6 double stirrups at 175 mm. All within 2 %."""
    r = design_shear(
        element_id="B2",
        location="span1_start",
        section=BeamSection(b_mm=250.0, h_mm=400.0, d_mm=372.0, d2_mm=50.0),
        materials=EC2ShearMaterials(25.0, 500.0),
        links=Links(6.0, 2, 30.0),
        shear_N=115.52e3,
        as_provided_mm2=565.0,
        code=CEN,
    )

    def val(key: str) -> float:
        v = next(s.value for s in r.steps if s.id.endswith(key))
        assert isinstance(v, float)
        return v

    assert r.v_rd_c_N / 1e3 == pytest.approx(47.90, rel=PUBLISHED_REL)
    assert r.cot_theta == 2.5
    assert r.asw_s_req_mm2_per_mm == pytest.approx(0.317, rel=PUBLISHED_REL)
    assert val(".asw_s_min") == pytest.approx(0.200, rel=PUBLISHED_REL)
    assert val(".sl_max") == pytest.approx(279.0, rel=PUBLISHED_REL)
    assert val(".v_rd_max") == pytest.approx(259.8, rel=PUBLISHED_REL)  # at cot θ 2.5
    assert r.s_prov_mm == 175.0
