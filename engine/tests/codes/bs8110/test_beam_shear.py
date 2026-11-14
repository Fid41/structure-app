"""BS 8110-1 beam shear (spec 04 step 2, unit 2.4).

Spec 04 §6: every case is verified against two independent sources.

- Minimum-links band: (1) founder's hand check (b 300, d 540, As 936, fcu 30, fyv 460,
  V 150 kN, Amd 3), and (2) founder's Excel sheet `docs/verification/RC_Design_BS8110.xlsx`,
  sheet "Beam Design", section 7 rows 93-103 (default inputs: b 300, d 555, As 942.5,
  fcu 25, fyv 250, V 129.144 kN, 0.95fyv → "1997 original" edition).
- Designed-links band: (1) Structville, "Comparison of shear design procedures according
  to EC2 and BS 8110-1:1997" (structville.com, July 2017), BS 8110 support A: b 400,
  d 543, As 4825, fcu 35, fyv 460, V 500.46 kN, 0.95fyv → "1997 original" edition.
  The page prints the Asv/sv formula inverted; its numbers follow bv(v - vc)/(0.95fyv).
  (2) Independent hand calculation of the same section (Amd 3). A second external
  source for this band is still open (VERIFY, progress tracker).
- Other cases: hand calculations from cl. 3.4.5.2 / Tables 3.7, 3.8, arithmetic beside
  each test (0.1 %, hand values to 5-6 s.f.).
"""

import math

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.bs8110.beam import BeamSection, Flange
from engine.codes.bs8110.beam_shear import Links, ShearMaterials, ShearResult, design_shear
from engine.design import DesignInputError

REL = 1e-3
FOUNDER_REL = 5e-3  # founder's hand check is rounded to 3 decimal places (vc 0.560)
PUBLISHED_REL = 0.02  # spec 04 / code-standards §3 tolerance against an external source
AMD3 = BS8110()  # fyv/γms = 460/1.15 = 400 MPa
ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))  # fyv/1.05
SECTION = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
C30 = ShearMaterials(fcu_MPa=30.0, fyv_MPa=460.0)
Y10_2 = Links(diameter_mm=10.0, legs=2, cover_mm=30.0)


def _design(
    shear_kN: float,
    *,
    section: BeamSection = SECTION,
    materials: ShearMaterials = C30,
    links: Links = Y10_2,
    as_mm2: float = 936.0,
    code: BS8110 = AMD3,
) -> ShearResult:
    return design_shear(
        element_id="B1",
        location="supportA",
        section=section,
        materials=materials,
        links=links,
        shear_N=shear_kN * 1e3,
        as_provided_mm2=as_mm2,
        code=code,
    )


def _steps(result: ShearResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: ShearResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


# --- Two-source verification ------------------------------------------------------


def test_founder_hand_check_minimum_links() -> None:
    """Founder: v 0.926, vc 0.560, minimum links, Asv/sv 0.300 mm²/mm, sv,max 405 mm."""
    r = _design(150.0)
    assert r.v_MPa == pytest.approx(0.926, rel=FOUNDER_REL)
    assert r.vc_MPa == pytest.approx(0.560, rel=FOUNDER_REL)
    assert r.band == "minimum"
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(0.300, rel=FOUNDER_REL)
    assert _value(r, "sv_max") == pytest.approx(405.0, rel=FOUNDER_REL)
    assert r.status == "pass"


def test_founder_excel_sheet_minimum_links() -> None:
    """RC_Design_BS8110.xlsx "Beam Design" E95-E101: v 0.775640, vmax 4, vc 0.522801,
    Asv/sv 0.505263, sv 310.887 (E100), 0.75d 416.25. Excel uses 0.95fyv = 237.5;
    the original edition gives 250/1.05 = 238.1 (-0.25 % on Asv/sv)."""
    r = _design(
        129.144,
        section=BeamSection(b_mm=300.0, h_mm=600.0, d_mm=555.0, d2_mm=43.0),
        materials=ShearMaterials(fcu_MPa=25.0, fyv_MPa=250.0),
        as_mm2=942.477796,
        code=ORIGINAL,
    )
    assert r.v_MPa == pytest.approx(0.775640, rel=PUBLISHED_REL)
    assert r.v_max_MPa == pytest.approx(4.0, rel=PUBLISHED_REL)
    assert r.vc_MPa == pytest.approx(0.522801, rel=PUBLISHED_REL)
    assert r.band == "minimum"
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(0.505263, rel=PUBLISHED_REL)
    assert _value(r, "sv_calc") == pytest.approx(310.887, rel=PUBLISHED_REL)
    assert _value(r, "sv_max") == pytest.approx(416.25, rel=PUBLISHED_REL)
    assert r.sv_mm == pytest.approx(_value(r, "sv_calc"))


STRUCTVILLE = BeamSection(b_mm=400.0, h_mm=600.0, d_mm=543.0, d2_mm=50.0)
C35 = ShearMaterials(fcu_MPa=35.0, fyv_MPa=460.0)


def test_published_structville_designed_links() -> None:
    """Published: v 2.304, vmax 4.732, 100As/bd 2.221, (400/d)^¼ → 1.0, vc 0.922,
    vc + 0.4 = 1.322, Asv/sv 1.264, 0.75d 407.25."""
    r = _design(500.46, section=STRUCTVILLE, materials=C35, as_mm2=4825.0, code=ORIGINAL)
    assert r.v_MPa == pytest.approx(2.304, rel=PUBLISHED_REL)
    assert r.v_max_MPa == pytest.approx(4.732, rel=PUBLISHED_REL)
    assert _value(r, "rho") == pytest.approx(2.221, rel=PUBLISHED_REL)
    assert _value(r, "depth_factor") == 1.0
    assert r.vc_MPa == pytest.approx(0.922, rel=PUBLISHED_REL)
    assert r.band == "designed"
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(1.264, rel=PUBLISHED_REL)
    assert _value(r, "sv_max") == pytest.approx(407.25, rel=PUBLISHED_REL)


def test_hand_calc_designed_links_amd3() -> None:
    """Structville section, Amd 3. v = 500460/(400 × 543) = 2.304144.
    100As/bd = 482500/217200 = 2.221455, ^(1/3) = 1.304797; (35/25)^(1/3) = 1.118689;
    vc = 0.79 × 1.304797 × 1 × 1.118689 / 1.25 = 0.922507.
    Asv/sv = 400 × (2.304144 - 0.922507) / (460/1.15) = 1.381637.
    Asv = 2 × π × 10²/4 = 157.0796; sv = 157.0796/1.381637 = 113.691 < 407.25."""
    r = _design(500.46, section=STRUCTVILLE, materials=C35, as_mm2=4825.0)
    assert r.v_MPa == pytest.approx(2.304144, rel=REL)
    assert r.vc_MPa == pytest.approx(0.922507, rel=REL)
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(1.381637, rel=REL)
    assert r.sv_mm == pytest.approx(113.691, rel=REL)


def test_edition_changes_link_area_by_gamma_ratio() -> None:
    amd3 = _design(500.46, section=STRUCTVILLE, materials=C35, as_mm2=4825.0)
    original = _design(500.46, section=STRUCTVILLE, materials=C35, as_mm2=4825.0, code=ORIGINAL)
    assert amd3.asv_sv_req_mm2_per_mm is not None
    assert original.asv_sv_req_mm2_per_mm is not None
    ratio = amd3.asv_sv_req_mm2_per_mm / original.asv_sv_req_mm2_per_mm
    assert ratio == pytest.approx(1.15 / 1.05, rel=1e-9)
    assert amd3.vc_MPa == original.vc_MPa


# --- Bands and limits (hand calcs) ------------------------------------------------


def test_nominal_band_still_gets_minimum_links() -> None:
    """V 40 kN: v = 40000/162000 = 0.246914 < 0.5 × 0.559366 = 0.279683."""
    r = _design(40.0)
    assert r.band == "nominal"
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(0.4 * 300 / 400, rel=REL)
    assert _steps(r)["band"].value == "minimum links"


def test_zero_shear_gives_minimum_links() -> None:
    r = _design(0.0)
    assert r.v_MPa == 0.0
    assert r.band == "nominal"
    assert r.asv_sv_req_mm2_per_mm == pytest.approx(0.300, rel=REL)
    assert r.status == "pass"


def test_spacing_capped_at_three_quarters_d() -> None:
    """Minimum links: sv = 157.0796 / 0.3 = 523.6 > 0.75 × 540 = 405."""
    r = _design(150.0)
    assert _value(r, "sv_calc") == pytest.approx(523.599, rel=REL)
    assert r.sv_mm == pytest.approx(405.0, rel=1e-12)


def test_shear_above_vmax_fails_and_stops() -> None:
    """V 800 kN: v = 4.938 > 0.8√30 = 4.38178."""
    r = _design(800.0)
    assert r.status == "fail"
    assert r.v_max_MPa == pytest.approx(4.38178, rel=REL)
    assert r.vc_MPa is None
    assert r.band is None
    assert r.asv_sv_req_mm2_per_mm is None
    assert r.sv_mm is None
    assert list(_steps(r)) == ["V", "v", "vmax"]
    vmax_step = _steps(r)["vmax"]
    assert vmax_step.check is not None
    assert vmax_step.check.status == "fail"


def test_vmax_limited_to_5_mpa() -> None:
    """fcu 40: 0.8√40 = 5.0596 > 5."""
    r = _design(500.0, materials=ShearMaterials(fcu_MPa=40.0, fyv_MPa=460.0))
    assert r.v_max_MPa == 5.0
    assert r.status == "pass"


def test_steel_ratio_capped_at_3() -> None:
    """As 6000: 100As/bd = 3.70 → 3; vc = 0.79 × 3^(1/3) × 1.062659 / 1.25 = 0.968616."""
    r = _design(150.0, as_mm2=6000.0)
    assert _value(r, "rho") == 3.0
    assert r.vc_MPa == pytest.approx(0.968616, rel=REL)


def test_depth_factor_above_one_for_shallow_beam() -> None:
    """d 350: (400/350)^¼ = 1.033946; 100As/bd = 0.891429, ^(1/3) = 0.962416;
    vc = 0.79 × 0.962416 × 1.033946 × 1.062659 / 1.25 = 0.668301."""
    shallow = BeamSection(b_mm=300.0, h_mm=400.0, d_mm=350.0, d2_mm=50.0)
    r = _design(50.0, section=shallow)
    assert _value(r, "depth_factor") == pytest.approx(1.033946, rel=REL)
    assert r.vc_MPa == pytest.approx(0.668301, rel=REL)


def test_fcu_capped_at_40_for_vc() -> None:
    """fcu 50 → (40/25)^(1/3) = 1.169607; vc = 0.79 × 0.83289 × 1.169607 / 1.25 = 0.615666."""
    r = _design(150.0, materials=ShearMaterials(fcu_MPa=50.0, fyv_MPa=460.0))
    assert _value(r, "fcu_factor") == pytest.approx(1.169607, rel=REL)
    assert r.vc_MPa == pytest.approx(0.615666, rel=REL)


def test_lateral_leg_spacing_check() -> None:
    """b 1200, 2 legs: (1200 - 60 - 10)/1 = 1130 > d 540 fails; 4 legs: 376.7 passes."""
    wide = BeamSection(b_mm=1200.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    two = _design(150.0, section=wide)
    four = _design(150.0, section=wide, links=Links(diameter_mm=10.0, legs=4, cover_mm=30.0))
    lateral_two = _steps(two)["lateral"]
    assert lateral_two.value == pytest.approx(1130.0)
    assert lateral_two.check is not None and lateral_two.check.status == "fail"
    assert two.status == "fail"
    assert _value(four, "lateral") == pytest.approx(376.667, rel=REL)
    assert four.status == "pass"


def test_flanged_section_uses_web_width() -> None:
    tee = BeamSection(
        b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0, flange=Flange(bf_mm=1200.0, hf_mm=150.0)
    )
    assert _design(150.0, section=tee).v_MPa == pytest.approx(_design(150.0).v_MPa)


# --- Trace shape ------------------------------------------------------------------


@pytest.mark.parametrize("shear_kN", [0.0, 40.0, 150.0, 400.0, 800.0])
def test_every_step_has_clause_group_and_unique_id(shear_kN: float) -> None:
    r = _design(shear_kN)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "shear"
        assert s.id.startswith("beam.B1.shear.supportA.")
        assert s.clause.startswith("BS 8110-1:1997")
        assert s.formula


def test_checked_steps_and_strength_checks() -> None:
    steps = _steps(_design(150.0))
    checked = [k for k, s in steps.items() if s.check is not None]
    assert checked == [
        "vmax",
        "sv_prov",
        "sv_prov_strength",
        "sv_prov_max",
        "utilisation",
        "lateral",
    ]
    strength = [k for k, s in steps.items() if s.check is not None and s.check.strength]
    assert strength == ["vmax", "utilisation"]


def test_substituted_line_shows_the_numbers() -> None:
    assert _steps(_design(150.0))["v"].substituted == "v = 150000 / (300 × 540)"


def test_steps_round_trip_through_schema() -> None:
    result = DesignResult.from_steps(_design(400.0).steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- Input validation -------------------------------------------------------------


@pytest.mark.parametrize("shear_kN", [-1.0, math.inf, math.nan])
def test_invalid_shear_is_rejected(shear_kN: float) -> None:
    with pytest.raises(DesignInputError):
        _design(shear_kN)


@pytest.mark.parametrize("as_mm2", [0.0, -100.0, math.nan])
def test_invalid_steel_area_is_rejected(as_mm2: float) -> None:
    with pytest.raises(DesignInputError):
        _design(150.0, as_mm2=as_mm2)


@pytest.mark.parametrize(
    ("diameter_mm", "legs", "cover_mm"),
    [(0.0, 2, 30.0), (10.0, 1, 30.0), (10.0, 0, 30.0), (10.0, 2, -5.0), (10.0, 2, math.inf)],
)
def test_invalid_links_are_rejected(diameter_mm: float, legs: int, cover_mm: float) -> None:
    with pytest.raises(DesignInputError):
        Links(diameter_mm=diameter_mm, legs=legs, cover_mm=cover_mm)


def test_links_that_do_not_fit_are_rejected() -> None:
    with pytest.raises(DesignInputError):
        _design(150.0, links=Links(diameter_mm=10.0, legs=2, cover_mm=150.0))


def test_invalid_materials_are_rejected() -> None:
    with pytest.raises(DesignInputError):
        ShearMaterials(fcu_MPa=0.0, fyv_MPa=460.0)
    with pytest.raises(DesignInputError):
        ShearMaterials(fcu_MPa=30.0, fyv_MPa=-1.0)


@pytest.mark.parametrize(("element_id", "location"), [("", "supportA"), ("B1", "support A")])
def test_invalid_labels_are_rejected(element_id: str, location: str) -> None:
    with pytest.raises(DesignInputError):
        design_shear(
            element_id=element_id,
            location=location,
            section=SECTION,
            materials=C30,
            links=Y10_2,
            shear_N=150e3,
            as_provided_mm2=936.0,
            code=AMD3,
        )


# --- Spacing provided: rounded DOWN to 25 mm (founder checker review, 2026-11-14) ---------


def test_provided_spacing_rounds_down_from_the_0_75d_limit() -> None:
    # Founder hand check beam: Asv/sv 0.300, sv from strength 157.08 / 0.300 = 523.6,
    # 0.75d = 405 → required 405 → provided 400. (Asv/sv)prov = 157.08 / 400 = 0.3927,
    # utilisation 0.300 / 0.3927 = 0.764.
    r = _design(150.0)
    s = _steps(r)
    assert r.sv_mm == pytest.approx(405.0, rel=REL)
    assert r.sv_prov_mm == 400.0
    assert _value(r, "sv") == pytest.approx(405.0, rel=REL)  # required still shown
    assert _value(r, "asv_sv_prov") == pytest.approx(0.39270, rel=REL)
    assert _value(r, "utilisation") == pytest.approx(0.7639, rel=REL)
    for key in ("sv_prov", "sv_prov_strength", "sv_prov_max", "utilisation"):
        check = s[key].check
        assert check is not None and check.status == "pass", key
    assert s["utilisation"].check is not None and s["utilisation"].check.strength


@pytest.mark.parametrize(
    ("d_mm", "expected_mm"),
    [(549.33, 400.0), (552.0, 400.0), (512.0, 375.0), (500.0, 375.0), (533.34, 400.0)],
)
def test_reviewer_examples_412_414_384_round_down(d_mm: float, expected_mm: float) -> None:
    # Minimum links (sv from strength 523.6) so 0.75d governs: 0.75 × 549.33 = 412,
    # 0.75 × 552 = 414, 0.75 × 512 = 384 → 400, 400, 375; exact multiples stay
    # (0.75 × 500 = 375, 0.75 × 533.34 = 400.005 → 400).
    section = BeamSection(b_mm=300.0, h_mm=650.0, d_mm=d_mm, d2_mm=50.0)
    r = _design(100.0, section=section)
    assert r.sv_prov_mm == expected_mm
    assert r.sv_mm is not None and r.sv_prov_mm <= r.sv_mm


def test_provided_spacing_rounds_down_from_the_strength_spacing() -> None:
    # Designed links (Structville beam, Amd 3): Asv/sv 1.3816 with Y10 2 legs →
    # 157.08 / 1.3816 = 113.7 < 0.75d → provided 100 ≤ 113.7; utilisation 1.3816 / 1.5708.
    r = _design(
        500.46,
        section=BeamSection(b_mm=400.0, h_mm=600.0, d_mm=543.0, d2_mm=50.0),
        materials=ShearMaterials(fcu_MPa=35.0, fyv_MPa=460.0),
        as_mm2=4825.0,
    )
    s = _steps(r)
    assert _value(r, "sv_calc") == pytest.approx(113.69, rel=REL)
    assert r.sv_prov_mm == 100.0
    assert s["sv_prov_strength"].check is not None
    assert s["sv_prov_strength"].check.status == "pass"
    assert _value(r, "utilisation") == pytest.approx(1.3816 / 1.5708, rel=2e-3)


def test_spacing_below_25_mm_cannot_be_provided() -> None:
    # Very high shear with 2 small legs: sv from strength < 25 → provided 0, which fails
    # the 25 mm check and gives no utilisation step.
    r = _design(
        700.0,
        section=BeamSection(b_mm=400.0, h_mm=600.0, d_mm=543.0, d2_mm=50.0),
        materials=ShearMaterials(fcu_MPa=40.0, fyv_MPa=250.0),
        links=Links(diameter_mm=6.0, legs=2, cover_mm=30.0),
        as_mm2=4825.0,
    )
    s = _steps(r)
    assert r.sv_mm is not None and r.sv_mm < 25.0
    assert r.sv_prov_mm == 0.0
    assert s["sv_prov"].check is not None and s["sv_prov"].check.status == "fail"
    assert "utilisation" not in s
