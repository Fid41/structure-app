"""BS 8110-1 beam flexure (spec 04 step 1, unit 2.3).

Spec 04 §6: every case is verified against two independent sources (published example,
founder's Excel sheet, ProtaStructure, or BS 8110-3 charts).

- Singly and doubly reinforced: structuralguide.com "Beam Design to BS 8110" and
  "Doubly Reinforced Beam Design to BS 8110" (published K, z) with the founder's hand
  calculation of As and As' (`test_published_*`, 2 %).
- Other cases: independent hand calculations from the cl. 3.4.4.4 / 3.4.4.5 equations,
  arithmetic written beside each test (0.1 %, hand values rounded to 4-5 s.f.). The
  doubly reinforced and flanged cases are one source only, marked VERIFY until the
  founder supplies Excel/ProtaStructure results.
"""

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.bs8110.beam import (
    BeamMaterials,
    BeamSection,
    Face,
    Flange,
    FlexureResult,
    design_flexure,
)
from engine.design import DesignInputError

REL = 1e-3
PUBLISHED_REL = 0.02  # spec 04 / code-standards §3 tolerance against a published example
AMD3 = BS8110()  # fy/γms = 460/1.15 = 400 MPa
ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))  # 460/1.05
C30_460 = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)
RECT_300x600 = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)


def _design(
    section: BeamSection,
    moment_kNm: float,
    *,
    code: BS8110 = AMD3,
    face: Face = "sagging",
    materials: BeamMaterials = C30_460,
) -> FlexureResult:
    return design_flexure(
        element_id="B1",
        location="span1",
        face=face,
        section=section,
        materials=materials,
        moment_Nmm=moment_kNm * 1e6,
        code=code,
    )


def _steps(result: FlexureResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: FlexureResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


# --- Rectangular, singly reinforced -------------------------------------------------

# structuralguide.com, "Beam Design to BS 8110" (singly reinforced example):
# M = 250 kN·m, b = 225, d = 550, fcu = 25, fy = 460 → K = 0.147, z = 437.0 (published).
# As: founder's hand calc, 1309 mm² with 0.95fy ("1997 original"), 1430 mm² Amd 3.
# h is not given here and not used by flexure; 600 is any value > d.
PUBLISHED_SINGLY = BeamSection(b_mm=225.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
C25_460 = BeamMaterials(fcu_MPa=25.0, fy_MPa=460.0)


def test_published_singly_k_and_z() -> None:
    result = _design(PUBLISHED_SINGLY, 250.0, materials=C25_460)
    assert _value(result, "K") == pytest.approx(0.147, rel=PUBLISHED_REL)
    assert result.z_mm == pytest.approx(437.0, rel=PUBLISHED_REL)


def test_published_singly_as_original_edition() -> None:
    # Engine: 460/1.05 = 438.1 MPa → 1305.9 mm². The 1309 uses 0.95 × 460 = 437 MPa
    # (0.95fy is the rounded form of fy/1.05); difference -0.24 %.
    result = _design(PUBLISHED_SINGLY, 250.0, materials=C25_460, code=ORIGINAL)
    assert result.as_req_mm2 == pytest.approx(1309.0, rel=PUBLISHED_REL)


def test_published_singly_as_amd3() -> None:
    result = _design(PUBLISHED_SINGLY, 250.0, materials=C25_460)
    assert result.as_req_mm2 == pytest.approx(1430.0, rel=PUBLISHED_REL)


def test_singly_reinforced_amd3() -> None:
    # K = 185e6 / (300 × 540² × 30) = 0.07049
    # z = 540 [0.5 + √(0.25 - 0.07049/0.9)] = 493.74 mm (< 0.95d = 513)
    # x = (540 - 493.74)/0.45 = 102.80 mm; As = 185e6 / (400 × 493.74) = 936.72 mm²
    result = _design(RECT_300x600, 185.0)
    assert _value(result, "K") == pytest.approx(0.07049, rel=REL)
    assert result.z_mm == pytest.approx(493.74, rel=REL)
    assert result.x_mm == pytest.approx(102.80, rel=REL)
    assert result.as_req_mm2 == pytest.approx(936.72, rel=REL)
    assert result.as2_req_mm2 == 0.0
    assert _steps(result)["compression_steel"].value == "singly reinforced"
    assert _steps(result)["compression_steel"].formula == "K ≤ K': singly reinforced"
    assert result.status == "pass"


def test_singly_reinforced_original_edition_uses_its_gamma_ms() -> None:
    # fy/γms = 460/1.05 = 438.10 MPa; As = 185e6 / (438.10 × 493.74) = 855.27 mm²
    result = _design(RECT_300x600, 185.0, code=ORIGINAL)
    assert _value(result, "fyd") == pytest.approx(438.10, rel=REL)
    assert result.as_req_mm2 == pytest.approx(855.27, rel=REL)
    assert "BS 8110-1:1997 cl. 3.4.4.4" in _steps(result)["K"].clause


def test_lever_arm_capped_at_0_95d() -> None:
    # K = 50e6 / (300 × 540² × 30) = 0.01905 → z from K = 528.7 > 0.95d = 513 → z = 513
    # x = (540 - 513)/0.45 = 60.0; As = 50e6 / (400 × 513) = 243.66 mm²
    result = _design(RECT_300x600, 50.0)
    assert _value(result, "z_calc") > 513.0
    assert result.z_mm == pytest.approx(513.0, rel=REL)
    assert result.x_mm == pytest.approx(60.0, rel=REL)
    assert result.as_req_mm2 == pytest.approx(243.66, rel=REL)


def test_zero_moment_needs_no_flexural_steel() -> None:
    result = _design(RECT_300x600, 0.0)
    assert result.as_req_mm2 == 0.0
    assert result.z_mm == pytest.approx(513.0, rel=REL)
    assert result.status == "pass"


def test_k_exactly_k_prime_is_singly_reinforced() -> None:
    moment_kNm = 0.156 * 300 * 540**2 * 30 / 1e6
    result = _design(RECT_300x600, moment_kNm)
    assert result.as2_req_mm2 == 0.0


# --- Rectangular, doubly reinforced (K > K') ----------------------------------------
# VERIFY: second source (founder's Excel / ProtaStructure) for the doubly reinforced cases.

# structuralguide.com, "Doubly Reinforced Beam Design to BS 8110" (source 1):
# M = 250 kN·m, b = 225, h = 500, d = 450, d' = 48, fcu = 25, fy = 460, page uses 0.95fy
# ("1997 original"). Published: K = 0.219, z = 349.6. The page's As' = 277 mm² is an
# arithmetic error; founder's independent hand calc (0.95fy): x = 223.1, d'/x = 0.215
# (yields), As' = 411.6 mm², As = 1574.7 mm². Engine uses 460/1.05 = 438.1 MPa, not
# 0.95 × 460 = 437, so As' and As come out about 0.25 % lower.
PUBLISHED_DOUBLY = BeamSection(b_mm=225.0, h_mm=500.0, d_mm=450.0, d2_mm=48.0)


def test_published_doubly_original_edition() -> None:
    result = _design(PUBLISHED_DOUBLY, 250.0, materials=C25_460, code=ORIGINAL)
    assert _value(result, "K") == pytest.approx(0.219, rel=PUBLISHED_REL)
    assert result.z_mm == pytest.approx(349.6, rel=PUBLISHED_REL)
    assert result.x_mm == pytest.approx(223.1, rel=PUBLISHED_REL)
    assert _value(result, "d2_x") == pytest.approx(0.215, rel=PUBLISHED_REL)
    assert _value(result, "fsc") == _value(result, "fyd")  # compression steel yields
    assert result.as2_req_mm2 == pytest.approx(411.6, rel=PUBLISHED_REL)  # not 277
    assert result.as_req_mm2 == pytest.approx(1574.7, rel=PUBLISHED_REL)


DOUBLY = BeamSection(b_mm=230.0, h_mm=500.0, d_mm=440.0, d2_mm=50.0)


def test_doubly_reinforced_compression_steel_yields() -> None:
    # K = 300e6 / (230 × 440² × 30) = 0.22458 > 0.156
    # z = 440 [0.5 + √(0.25 - 0.156/0.9)] = 341.83; x = (440 - 341.83)/0.45 = 218.15
    # (d'/x)lim = 1 - 400/(200000 × 0.0035) = 0.42857; d'/x = 50/218.15 = 0.22920 → fsc = 400
    # As' = (0.22458 - 0.156) × 30 × 230 × 440² / (400 × 390) = 587.24 mm²
    # As = 0.156 × 30 × 230 × 440² / (400 × 341.83) + 587.24 = 2111.32 mm²
    result = _design(DOUBLY, 300.0)
    assert _steps(result)["compression_steel"].value == "required"
    assert result.z_mm == pytest.approx(341.83, rel=REL)
    assert result.x_mm == pytest.approx(218.15, rel=REL)
    assert _value(result, "d2_x_limit") == pytest.approx(0.42857, rel=REL)
    assert _value(result, "fsc") == pytest.approx(400.0, rel=REL)
    assert result.as2_req_mm2 == pytest.approx(587.24, rel=REL)
    assert result.as_req_mm2 == pytest.approx(2111.32, rel=REL)
    assert result.status == "pass"


def test_doubly_reinforced_compression_steel_below_yield() -> None:
    # d' = 110: d'/x = 110/218.15 = 0.50423 > 0.42857
    # fsc = 200000 × 0.0035 × (1 - 0.50423) = 347.04 MPa
    # As' = (0.22458 - 0.156) × 30 × 230 × 440² / (347.04 × 330) = 799.92 mm²
    # As = 1524.08 + 799.92 × 347.04/400 = 2218.09 mm²
    section = BeamSection(b_mm=230.0, h_mm=500.0, d_mm=440.0, d2_mm=110.0)
    result = _design(section, 300.0)
    assert _value(result, "d2_x") == pytest.approx(0.50423, rel=REL)
    assert _value(result, "fsc") == pytest.approx(347.04, rel=REL)
    assert result.as2_req_mm2 == pytest.approx(799.92, rel=REL)
    assert result.as_req_mm2 == pytest.approx(2218.09, rel=REL)


def test_compression_steel_outside_compression_zone_is_rejected() -> None:
    section = BeamSection(b_mm=230.0, h_mm=500.0, d_mm=440.0, d2_mm=230.0)  # x = 218
    with pytest.raises(DesignInputError, match="compression zone"):
        _design(section, 300.0)


# --- Flanged sections ---------------------------------------------------------------
# VERIFY: second source (founder's Excel / ProtaStructure) for the flanged cases.

T_WIDE = BeamSection(
    b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0, flange=Flange(bf_mm=1200.0, hf_mm=150.0)
)
T_NARROW = BeamSection(
    b_mm=250.0, h_mm=560.0, d_mm=500.0, d2_mm=50.0, flange=Flange(bf_mm=600.0, hf_mm=100.0)
)


def test_flanged_neutral_axis_in_flange_designs_as_rectangular_bf() -> None:
    # Mf = 0.45 × 30 × 1200 × 150 × (540 - 75) = 1129.95 kN·m ≥ 400 → b = bf = 1200
    # K = 400e6 / (1200 × 540² × 30) = 0.03810 → z = 0.95d = 513; As = 400e6/(400 × 513)
    result = _design(T_WIDE, 400.0)
    steps = _steps(result)
    assert _value(result, "Mf") == pytest.approx(1129.95, rel=REL)
    assert steps["neutral_axis"].value == "within flange"
    assert _value(result, "b") == 1200.0
    assert _value(result, "K") == pytest.approx(0.03810, rel=REL)
    assert result.as_req_mm2 == pytest.approx(1949.32, rel=REL)


def test_flanged_neutral_axis_below_flange_uses_equation_1() -> None:
    # Mf = 0.45 × 30 × 600 × 100 × 450 = 364.5 kN·m < 450 → below flange
    # hf = 100 < 0.45d = 225 ✓
    # βf = 0.45 × 0.2 × (1 - 250/600) × (1 - 0.1) + 0.15 × 250/600 = 0.10975
    # βf fcu bf d² = 0.10975 × 30 × 600 × 500² = 493.875 kN·m ≥ 450 ✓
    # As = [450e6 + 0.1 × 30 × 250 × 500 × (225 - 100)] / (400 × 450) = 2760.42 mm²
    result = _design(T_NARROW, 450.0)
    steps = _steps(result)
    assert _value(result, "Mf") == pytest.approx(364.5, rel=REL)
    assert steps["neutral_axis"].value == "below flange"
    assert _value(result, "beta_f") == pytest.approx(0.10975, rel=REL)
    mu = steps["Mu"].check
    assert mu is not None and mu.limit == pytest.approx(493.875, rel=REL)
    assert mu.status == "pass"
    assert result.as_req_mm2 == pytest.approx(2760.42, rel=REL)
    assert "cl. 3.4.4.5" in steps["As"].clause
    assert result.status == "pass"


def test_flanged_moment_above_beta_f_limit_fails() -> None:
    result = _design(T_NARROW, 520.0)  # > 493.875 kN·m
    assert result.status == "fail"
    assert result.as_req_mm2 is None
    mu = _steps(result)["Mu"].check
    assert mu is not None and mu.status == "fail"


def test_flanged_deep_flange_outside_equation_1_fails() -> None:
    # d = 300: 0.45d = 135 ≤ hf = 150; Mf = 0.45 × 30 × 600 × 150 × 225 = 273.4 kN·m < 300
    section = BeamSection(
        b_mm=200.0, h_mm=350.0, d_mm=300.0, d2_mm=40.0, flange=Flange(bf_mm=600.0, hf_mm=150.0)
    )
    result = _design(section, 300.0)
    check = _steps(result)["hf_limit"].check
    assert check is not None and check.status == "fail"
    assert result.status == "fail"
    assert result.as_req_mm2 is None


def test_flanged_hogging_uses_web_width() -> None:
    # Flange in tension → b = bw = 300. K = 150e6/(300 × 540² × 30) = 0.05716
    # z = 503.20; As = 150e6 / (400 × 503.20) = 745.23 mm²
    result = _design(T_WIDE, 150.0, face="hogging")
    assert _value(result, "b") == 300.0
    assert _value(result, "K") == pytest.approx(0.05716, rel=REL)
    assert result.as_req_mm2 == pytest.approx(745.23, rel=REL)
    assert "Mf" not in _steps(result)


# --- Trace quality ------------------------------------------------------------------

ALL_CASES = [
    (RECT_300x600, 185.0, "sagging"),
    (DOUBLY, 300.0, "sagging"),
    (T_WIDE, 400.0, "sagging"),
    (T_NARROW, 450.0, "sagging"),
    (T_NARROW, 520.0, "sagging"),
    (T_WIDE, 150.0, "hogging"),
]


@pytest.mark.parametrize(("section", "moment_kNm", "face"), ALL_CASES)
def test_every_step_has_clause_group_and_unique_id(
    section: BeamSection, moment_kNm: float, face: Face
) -> None:
    result = _design(section, moment_kNm, face=face)
    ids = [s.id for s in result.steps]
    assert len(ids) == len(set(ids))
    for s in result.steps:
        assert s.group == "flexure"
        assert s.id.startswith("beam.B1.flexure.span1.")
        assert s.clause.startswith("BS 8110-1:1997 + Amd 3 (2007) ")
        assert s.formula
        # The design moment is an input (founder: one line with its governing arrangement),
        # so it has nothing to substitute; every calculated step shows its numbers.
        assert s.substituted or s.id.endswith(".M")


def test_design_moment_is_one_line_with_its_governing_arrangement() -> None:
    result = design_flexure(
        element_id="B1",
        location="span1",
        face="sagging",
        section=RECT_300x600,
        materials=C30_460,
        moment_Nmm=185e6,
        code=AMD3,
        governing_case="alternate spans 1, 3 loaded",
    )
    m = _steps(result)["M"]
    assert (m.title, m.formula, m.substituted) == (
        "Design moment (sagging)",
        "M, governing: alternate spans 1, 3 loaded",
        "",
    )
    assert m.value == pytest.approx(185.0)


def test_substituted_line_shows_the_numbers() -> None:
    k = _steps(_design(RECT_300x600, 185.0))["K"]
    assert k.substituted == "K = 185 × 10⁶ / (300 × 540² × 30)"


def test_steps_round_trip_through_schema() -> None:
    result = _design(DOUBLY, 300.0)
    design = DesignResult.from_steps(result.steps)
    model = DesignResultModel.from_domain(design)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == design


# --- Input validation ---------------------------------------------------------------


@pytest.mark.parametrize(
    "dims_mm",
    [
        (0.0, 600.0, 540.0, 50.0),  # b, h, d, d'
        (300.0, 600.0, 600.0, 50.0),
        (300.0, 600.0, 540.0, 540.0),
        (300.0, float("nan"), 540.0, 50.0),
    ],
)
def test_invalid_section_is_rejected(dims_mm: tuple[float, float, float, float]) -> None:
    with pytest.raises(DesignInputError):
        BeamSection(*dims_mm)


@pytest.mark.parametrize(
    "flange", [Flange(bf_mm=200.0, hf_mm=100.0), Flange(bf_mm=600.0, hf_mm=600.0)]
)
def test_invalid_flange_is_rejected(flange: Flange) -> None:
    with pytest.raises(DesignInputError):
        BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0, flange=flange)


def test_invalid_materials_are_rejected() -> None:
    with pytest.raises(DesignInputError):
        BeamMaterials(fcu_MPa=-30.0, fy_MPa=460.0)


@pytest.mark.parametrize("moment_kNm", [-1.0, float("inf")])
def test_invalid_moment_is_rejected(moment_kNm: float) -> None:
    with pytest.raises(DesignInputError):
        _design(RECT_300x600, moment_kNm)


@pytest.mark.parametrize(("element_id", "location"), [(" ", "span1"), ("B1", "span 1"), ("B1", "")])
def test_invalid_labels_are_rejected(element_id: str, location: str) -> None:
    with pytest.raises(DesignInputError):
        design_flexure(
            element_id=element_id,
            location=location,
            face="sagging",
            section=RECT_300x600,
            materials=C30_460,
            moment_Nmm=1e6,
            code=AMD3,
        )
