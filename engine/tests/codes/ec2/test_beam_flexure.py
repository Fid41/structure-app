"""EN 1992-1-1 beam flexure (spec 07 step 1, unit 2.9: 1a rectangular, 1b flanged).

Two independent sources per case (spec 04 §6, founder rule); published numbers are
re-checked by hand before use.

- Singly, z from K: founder hand check (2026-11-14), b 300, d 550, fck 30, fyk 500,
  M 250 kN·m: fyd 434.8, K 0.0918; UK NA z 501.1, As 1147; CEN z 509.1, As 1129.
  Second source (spec 07 §6 as amended): Structville support 3 below checks the same
  K/z/As chain with the 0.95d cap; founder hand check + published page meet the rule.
- Singly, z capped at 0.95d: Structville, "Design of reinforced concrete beams" (2020),
  support 3 hogging, b = bw 230, d 399, fck 25, fyk 460, M 36.296 kN·m: k 0.0396,
  z = 0.95d, As 240 mm² (page uses 0.87fyk = 400.2; engine fyk/1.15 = 400.0).
  Re-checked by hand: K 0.03965, As 239.4.
- Doubly: Structville, "Design of doubly reinforced beams", support A, b 400, d 534,
  d2 58, fck 35, fyk 500, M 761.24 kN·m, K' 0.167: K 0.1906, z 0.82d = 437.88,
  x 240.3, d2/x 0.241 < 0.38, As2 457, As 3957 mm². Re-checked by hand: K 0.19068
  (page prints 0.1906), As2 456.6 and As 3957 with its 0.167 and 0.87fyk. The engine
  derives K' = 0.16728 from x/d = 0.45, so As2 is 451.4 (-1.2 %) and As 3959 (+0.05 %).
  Second source for doubly: VERIFY (founder Excel / ProtaStructure).
- Other cases: independent hand calculations (0.1 %), values in the comments.
"""

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.ec2 import EC2, EC2NationalAnnex
from engine.codes.ec2.beam import EC2BeamMaterials, EC2FlexureResult, design_flexure, k_prime
from engine.design import DesignInputError
from engine.design.beam_geometry import BeamSection, Face, Flange

REL = 1e-3
PUBLISHED_REL = 0.02
UK = EC2()  # αcc 0.85, γc 1.5, γs 1.15
CEN = EC2(CodeSettings(edition=EC2NationalAnnex.CEN.value))  # αcc 1.0
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
C35_500 = EC2BeamMaterials(fck_MPa=35.0, fyk_MPa=500.0)
C25_460 = EC2BeamMaterials(fck_MPa=25.0, fyk_MPa=460.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
STRUCTVILLE_SUP3 = BeamSection(b_mm=230.0, h_mm=450.0, d_mm=399.0, d2_mm=50.0)
STRUCTVILLE_DOUBLY = BeamSection(b_mm=400.0, h_mm=600.0, d_mm=534.0, d2_mm=58.0)
SHALLOW = BeamSection(b_mm=300.0, h_mm=450.0, d_mm=400.0, d2_mm=80.0)


def _design(
    section: BeamSection,
    moment_kNm: float,
    *,
    code: EC2 = UK,
    materials: EC2BeamMaterials = C30_500,
    face: Face = "sagging",
) -> EC2FlexureResult:
    return design_flexure(
        element_id="B1",
        location="span1",
        face=face,
        section=section,
        materials=materials,
        moment_Nmm=moment_kNm * 1e6,
        code=code,
    )


def _steps(result: EC2FlexureResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: EC2FlexureResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


# --- K' -----------------------------------------------------------------------------


def test_k_prime_follows_alpha_cc() -> None:
    # u = 0.8 × 0.45 = 0.36; K' = (αcc/1.5) × 0.36 × 0.82
    assert k_prime(UK) == pytest.approx(0.85 / 1.5 * 0.36 * 0.82, rel=1e-12)  # 0.16728
    assert k_prime(CEN) == pytest.approx(1.0 / 1.5 * 0.36 * 0.82, rel=1e-12)  # 0.19680
    assert _steps(_design(FOUNDER, 250.0))["K_prime"].value == pytest.approx(0.16728, rel=REL)


# --- Singly reinforced ----------------------------------------------------------------


def test_founder_singly_uk_na() -> None:
    result = _design(FOUNDER, 250.0)
    assert _value(result, "fyd") == pytest.approx(434.8, rel=PUBLISHED_REL)
    assert _value(result, "K") == pytest.approx(0.0918, rel=PUBLISHED_REL)
    assert _value(result, "z") == pytest.approx(501.1, rel=PUBLISHED_REL)
    assert result.as_req_mm2 == pytest.approx(1147.0, rel=PUBLISHED_REL)
    # hand: z 501.087, x = 2(550 - 501.087)/0.8 = 122.28, As 1147.51
    assert result.z_mm == pytest.approx(501.087, rel=REL)
    assert result.x_mm == pytest.approx(122.28, rel=REL)
    assert result.as_req_mm2 == pytest.approx(1147.51, rel=REL)
    assert result.as2_req_mm2 == 0.0
    assert result.status == "pass"


def test_founder_singly_cen() -> None:
    result = _design(FOUNDER, 250.0, code=CEN)
    assert _value(result, "fcd") == pytest.approx(20.0, rel=REL)  # 1.0 × 30 / 1.5
    assert _value(result, "z") == pytest.approx(509.1, rel=PUBLISHED_REL)
    assert result.as_req_mm2 == pytest.approx(1129.0, rel=PUBLISHED_REL)
    assert result.z_mm == pytest.approx(509.076, rel=REL)
    assert result.as_req_mm2 == pytest.approx(1129.50, rel=REL)


def test_structville_support_3_lever_arm_capped() -> None:
    result = _design(STRUCTVILLE_SUP3, 36.296, materials=C25_460, face="hogging")
    assert _value(result, "K") == pytest.approx(0.0396, rel=PUBLISHED_REL)
    assert result.as_req_mm2 == pytest.approx(240.0, rel=PUBLISHED_REL)
    # hand: z from K 384.51 > 0.95d = 379.05 → z 379.05; As = 36.296e6 / (400 × 379.05)
    assert _value(result, "z_calc") == pytest.approx(384.515, rel=REL)
    assert result.z_mm == pytest.approx(379.05, rel=REL)
    assert result.as_req_mm2 == pytest.approx(239.388, rel=REL)


def test_lever_arm_capped_at_0_95d() -> None:
    section = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    result = _design(section, 50.0)
    # hand: K 0.01905, z 530.76 → 513.0, x = 2 × 27 / 0.8 = 67.5, As 224.17
    assert result.z_mm == pytest.approx(513.0, rel=REL)
    assert result.x_mm == pytest.approx(67.5, rel=REL)
    assert result.as_req_mm2 == pytest.approx(224.17, rel=REL)


def test_zero_moment_needs_no_flexural_steel() -> None:
    result = _design(FOUNDER, 0.0)
    assert result.as_req_mm2 == 0.0
    assert result.z_mm == pytest.approx(0.95 * 550.0)


def test_k_exactly_k_prime_is_singly_reinforced() -> None:
    m_Nmm = k_prime(UK) * 300.0 * 550.0**2 * 30.0
    result = _design(FOUNDER, m_Nmm / 1e6)
    assert _steps(result)["compression_steel"].value == "singly reinforced"
    # z at K' = d(1 - 0.36/2) = 0.82d = 451.0; x = 0.45d = 247.5
    assert result.z_mm == pytest.approx(451.0, rel=1e-9)
    assert result.x_mm == pytest.approx(247.5, rel=1e-9)
    assert result.as2_req_mm2 == 0.0


# --- Doubly reinforced ----------------------------------------------------------------


def test_structville_doubly_uk_na() -> None:
    result = _design(STRUCTVILLE_DOUBLY, 761.24, materials=C35_500, face="hogging")
    steps = _steps(result)
    assert steps["compression_steel"].value == "required"
    assert _value(result, "K") == pytest.approx(0.1906, rel=PUBLISHED_REL)
    assert _value(result, "z") == pytest.approx(437.88, rel=PUBLISHED_REL)
    assert _value(result, "x") == pytest.approx(240.3, rel=PUBLISHED_REL)
    assert _value(result, "d2_x") == pytest.approx(0.241, rel=PUBLISHED_REL)
    assert _value(result, "fsc") == pytest.approx(434.78, rel=REL)  # yields: 0.241 ≤ 0.379
    assert result.as2_req_mm2 == pytest.approx(457.0, rel=PUBLISHED_REL)
    assert result.as_req_mm2 == pytest.approx(3957.0, rel=PUBLISHED_REL)
    # hand with derived K' 0.16728
    assert _value(result, "d2_x_limit") == pytest.approx(0.37888, rel=REL)
    assert result.as2_req_mm2 == pytest.approx(451.435, rel=REL)
    assert result.as_req_mm2 == pytest.approx(3959.17, rel=REL)


def test_alpha_cc_1_makes_the_structville_beam_singly() -> None:
    # CEN K' 0.1968 > K 0.19068: z = 534[0.5 + √(0.25 - 0.19068/1.3333)] = 441.67
    result = _design(STRUCTVILLE_DOUBLY, 761.24, code=CEN, materials=C35_500)
    assert _steps(result)["compression_steel"].value == "singly reinforced"
    assert result.z_mm == pytest.approx(441.666, rel=REL)
    assert result.as_req_mm2 == pytest.approx(3964.20, rel=REL)


def test_doubly_compression_steel_below_yield() -> None:
    result = _design(SHALLOW, 250.0)
    # hand: K = 250e6 / (300 × 400² × 30) = 0.17361; x 180, z 328, d2/x 0.4444 > 0.3789
    # σsc = 200000 × 0.0035 × (1 - 0.4444) = 388.89
    # As2 = (0.17361 - 0.16728) × 30 × 300 × 400² / (388.89 × 320) = 73.26
    # As = 0.16728 × 1.44e9 / (434.78 × 328) + 73.26 × 388.89 / 434.78 = 1754.65
    assert _value(result, "fsc") == pytest.approx(388.889, rel=REL)
    assert result.as2_req_mm2 == pytest.approx(73.26, rel=REL)
    assert result.as_req_mm2 == pytest.approx(1754.65, rel=REL)
    assert "d2/x > " in _steps(result)["fsc"].substituted


def test_compression_steel_outside_compression_zone_is_rejected() -> None:
    # d 400 → x = 180; d2 = 190 > x
    section = BeamSection(b_mm=300.0, h_mm=450.0, d_mm=400.0, d2_mm=190.0)
    with pytest.raises(DesignInputError, match="compression zone"):
        _design(section, 250.0)


# --- Flanged (step 1b) ----------------------------------------------------------------

# Structville "Design of reinforced concrete beams" (2020), L-beam mid-span: beff 895,
# bw 230, h 450, d 399, fck 25, fyk 460, M 36.66 kN·m: k 0.01029, z = 0.95d = 379.05,
# As 241.67 mm² (0.87fyk). The page gives no slab depth; hf = 150 is assumed here. Any
# hf ≥ λx ≈ 40 mm keeps the stress block in the flange and gives the same As.
# Re-checked by hand: k 0.010292, z 379.05, As = 36.66e6 / (400 × 379.05) = 241.79.
STRUCTVILLE_L = BeamSection(
    b_mm=230.0, h_mm=450.0, d_mm=399.0, d2_mm=50.0, flange=Flange(895.0, 150.0, "L")
)
# Below-flange case: independent hand calc only. VERIFY: second source.
T_600 = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(600.0, 100.0))


def test_structville_l_beam_stress_block_in_flange() -> None:
    result = _design(STRUCTVILLE_L, 36.66, materials=C25_460)
    steps = _steps(result)
    assert steps["neutral_axis"].value == "within flange"
    assert steps["b"].value == pytest.approx(895.0)
    assert _value(result, "K") == pytest.approx(0.01029, rel=PUBLISHED_REL)
    assert result.as_req_mm2 == pytest.approx(241.67, rel=PUBLISHED_REL)
    # hand: Mf = 0.85 × 25 / 1.5 × 895 × 150 × (399 - 75) = 616.21 kN·m
    assert _value(result, "Mf") == pytest.approx(616.2075, rel=REL)
    assert result.z_mm == pytest.approx(379.05, rel=REL)
    assert result.as_req_mm2 == pytest.approx(241.789, rel=REL)


def test_flanged_neutral_axis_below_flange() -> None:
    result = _design(T_600, 600.0)
    # hand (UK NA, η αcc fck/γc = 17.0 MPa):
    # Mf = 17 × 600 × 100 × 500 = 510.0 kN·m < 600 → below flange
    # MR,f = 17 × 300 × 100 × 500 = 255.0 kN·m; Kw = 345e6 / (300 × 550² × 30) = 0.12672
    # zw = 550 × [0.5 + √(0.25 - 0.12672/1.1333)] = 479.454
    # As = 255e6 / (434.783 × 500) + 345e6 / (434.783 × 479.454) = 1173.0 + 1655.0 = 2828.0
    steps = _steps(result)
    assert steps["neutral_axis"].value == "below flange"
    assert _value(result, "Mf") == pytest.approx(510.0, rel=REL)
    assert _value(result, "MRf") == pytest.approx(255.0, rel=REL)
    assert _value(result, "Kw") == pytest.approx(0.126722, rel=REL)
    assert _value(result, "z") == pytest.approx(479.454, rel=REL)
    assert result.as_req_mm2 == pytest.approx(2828.01, rel=REL)
    assert result.status == "pass"


def test_flanged_at_mf_is_continuous() -> None:
    # CEN: Mf = 20 × 600 × 100 × 500 = 600.0 kN·m = M. Stress block depth = hf, so
    # z = d - hf/2 = 500 and As = 600e6 / (434.783 × 500) = 2760.0 on either path.
    result = _design(T_600, 600.0, code=CEN)
    assert result.as_req_mm2 == pytest.approx(2760.0, rel=REL)
    just_below = _design(T_600, 599.999, code=CEN)
    just_above = _design(T_600, 600.001, code=CEN)
    assert _steps(just_below)["neutral_axis"].value == "within flange"
    assert _steps(just_above)["neutral_axis"].value == "below flange"
    assert just_above.as_req_mm2 == pytest.approx(2760.0, rel=REL)
    assert just_below.as_req_mm2 == pytest.approx(2760.0, rel=REL)


def test_flanged_web_above_k_prime_fails() -> None:
    # Kw = (900 - 255) e6 / (300 × 550² × 30) = 0.23691 > K' 0.16728
    result = _design(T_600, 900.0)
    kw = _steps(result)["Kw"]
    assert kw.value == pytest.approx(0.236915, rel=REL)
    assert kw.check is not None and kw.check.status == "fail"
    assert kw.check.limit == pytest.approx(0.16728, rel=REL)
    assert result.as_req_mm2 is None
    assert result.status == "fail"


def test_flanged_hogging_uses_web_width() -> None:
    # Flange in tension: b = bw = 300; same as FOUNDER rectangular (d 550, M 250).
    result = _design(T_600, 250.0, face="hogging")
    assert _steps(result)["b"].value == pytest.approx(300.0)
    assert "Mf" not in _steps(result)
    assert result.as_req_mm2 == pytest.approx(1147.51, rel=REL)


# --- Trace content --------------------------------------------------------------------

ALL_CASES = [
    (FOUNDER, 250.0, UK),
    (FOUNDER, 250.0, CEN),
    (STRUCTVILLE_SUP3, 36.296, UK),
    (STRUCTVILLE_DOUBLY, 761.24, UK),
    (SHALLOW, 250.0, CEN),
    (STRUCTVILLE_L, 36.66, UK),
    (T_600, 600.0, UK),
    (T_600, 900.0, CEN),
]


@pytest.mark.parametrize(("section", "moment_kNm", "code"), ALL_CASES)
def test_every_step_has_clause_group_and_unique_id(
    section: BeamSection, moment_kNm: float, code: EC2
) -> None:
    result = _design(section, moment_kNm, code=code)
    ids = [s.id for s in result.steps]
    assert len(ids) == len(set(ids))
    for s in result.steps:
        assert s.group == "flexure"
        assert s.id.startswith("beam.B1.flexure.span1.")
        assert (
            s.clause.startswith("BS EN 1992-1-1")
            or s.clause.startswith("EN 1992-1-1")
            or (s.clause == "Concrete Centre, How to: Beams (practice limit)")
        )
        assert s.formula
        assert s.substituted or s.id.endswith(".M")


@pytest.mark.parametrize(("section", "moment_kNm", "code"), ALL_CASES)
def test_no_bs_8110_terms_in_the_trace(section: BeamSection, moment_kNm: float, code: EC2) -> None:
    for s in _design(section, moment_kNm, code=code).steps:
        text = " ".join((s.title, s.clause, s.formula, s.substituted))
        for term in ("fcu", "γms", "BS 8110", "0.87", "0.95 fy", "fy/"):
            assert term not in text, (s.id, term)


def test_clauses_print_the_national_annex() -> None:
    uk = _steps(_design(FOUNDER, 250.0))["K"].clause
    cen = _steps(_design(FOUNDER, 250.0, code=CEN))["K"].clause
    assert uk == UK.clause_en1992("cl. 6.1")
    assert cen == CEN.clause_en1992("cl. 6.1")
    assert uk != cen


def test_substituted_line_shows_the_numbers() -> None:
    k = _steps(_design(FOUNDER, 250.0))["K"]
    assert k.substituted == "K = 250 × 10⁶ / (300 × 550² × 30)"


def test_steps_round_trip_through_schema() -> None:
    result = _design(STRUCTVILLE_DOUBLY, 761.24, materials=C35_500)
    design = DesignResult.from_steps(result.steps)
    model = DesignResultModel.from_domain(design)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == design


# --- Input validation -----------------------------------------------------------------


def test_fck_above_50_is_rejected_with_a_clear_message() -> None:
    with pytest.raises(DesignInputError, match="above C50/60"):
        EC2BeamMaterials(fck_MPa=55.0, fyk_MPa=500.0)
    EC2BeamMaterials(fck_MPa=50.0, fyk_MPa=500.0)


@pytest.mark.parametrize(("fck", "fyk"), [(-30.0, 500.0), (30.0, 0.0), (float("nan"), 500.0)])
def test_invalid_materials_are_rejected(fck: float, fyk: float) -> None:
    with pytest.raises(DesignInputError):
        EC2BeamMaterials(fck_MPa=fck, fyk_MPa=fyk)


@pytest.mark.parametrize("moment_kNm", [-1.0, float("inf")])
def test_invalid_moment_is_rejected(moment_kNm: float) -> None:
    with pytest.raises(DesignInputError):
        _design(FOUNDER, moment_kNm)


@pytest.mark.parametrize(("element_id", "location"), [(" ", "span1"), ("B1", "span 1")])
def test_invalid_labels_are_rejected(element_id: str, location: str) -> None:
    with pytest.raises(DesignInputError):
        design_flexure(
            element_id=element_id,
            location=location,
            face="sagging",
            section=FOUNDER,
            materials=C30_500,
            moment_Nmm=1e6,
            code=UK,
        )


# --- JRC report EUR 26566 EN (2014), "Eurocode 2: Background & Applications - Design of
# Concrete Buildings - Worked Examples", Ch. 3, T-beam axis 2: C25/30, B500, bw 250, h 400,
# d 372, hf 180, CEN recommended values (αcc 1.0). MEd from the report's frame analysis.

JRC_C25 = EC2BeamMaterials(25.0, 500.0)


def test_published_jrc_t_beam_support_b() -> None:
    """JRC p. 58: support B, MEd 132.9 kN·m on bw 250: z = 0.867d, As 947 mm² (within 2 %)."""
    r = design_flexure(
        element_id="B2",
        location="supportB",
        face="hogging",
        section=BeamSection(b_mm=250.0, h_mm=400.0, d_mm=372.0, d2_mm=50.0),
        materials=JRC_C25,
        moment_Nmm=132.9e6,
        code=CEN,
    )
    assert r.as_req_mm2 == pytest.approx(947.0, rel=PUBLISHED_REL)
    assert r.z_mm is not None
    assert r.z_mm / 372.0 == pytest.approx(0.867, rel=PUBLISHED_REL)


def test_published_jrc_t_beam_mid_span_lever_arm_cap() -> None:
    """JRC pp. 57-58: mid-span, MEd 89.3 kN·m, beff 2611 mm: the report keeps z = 0.9925d and
    gets As 556 mm². The engine's uncapped z (z_calc) matches; the engine then caps z at 0.95d
    (Concrete Centre practice limit, not in EN 1992-1-1) and gives As 581 mm², +4.5 %."""
    r = design_flexure(
        element_id="B2",
        location="span1",
        face="sagging",
        section=BeamSection(
            b_mm=250.0, h_mm=400.0, d_mm=372.0, d2_mm=50.0, flange=Flange(bf_mm=2611.2, hf_mm=180.0)
        ),
        materials=JRC_C25,
        moment_Nmm=89.3e6,
        code=CEN,
    )
    z_calc = next(s.value for s in r.steps if s.id.endswith(".z_calc"))
    assert isinstance(z_calc, float)
    assert z_calc / 372.0 == pytest.approx(0.9925, rel=PUBLISHED_REL)
    assert r.z_mm == pytest.approx(0.95 * 372.0)
    assert r.as_req_mm2 == pytest.approx(89.3e6 / (500 / 1.15 * 0.95 * 372.0), rel=1e-9)
    assert r.as_req_mm2 is not None and r.as_req_mm2 / 556.0 - 1 == pytest.approx(0.045, abs=0.003)
