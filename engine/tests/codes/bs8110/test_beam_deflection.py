"""BS 8110-1 beam deflection, span/effective depth method (spec 04 step 3a, unit 2.5a).

Sources:
- Founder's hand check (2026-11-12), simply supported, span 6 m, b 300, d 540,
  M 185 kN·m, As,req 936, 3Y20 (As,prov 942), no compression steel:
  Amd 3: M/bd² 2.115, fs 285.7, MF 1.079, allowable L/d 21.6, actual 11.1.
  Original edition: fs 304.7, MF 1.026, allowable 20.5. Rounded to 3-4 s.f. → 0.5 %.
- Founder's Excel sheet `docs/verification/RC_Design_BS8110.xlsx`, sheet "Beam Design",
  section 8 rows 105-116 (default inputs: simply supported, L 6 m, b 300, d 555,
  M 193.716 kN·m, As,req 891.404, 3T20 As,prov 942.478, 2T16 hangers As',prov 402.124,
  fy 460, fs = 2fy/3 → "1997 original" edition). Cell values to full precision.
- Other cases: hand calculations from Tables 3.9-3.11 and cl. 3.4.6.4, arithmetic beside
  each test (0.1 %).
"""

import math

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Flange
from engine.codes.bs8110.beam_deflection import (
    DeflectionResult,
    SupportCondition,
    check_deflection,
)
from engine.design import DesignInputError

REL = 1e-3
FOUNDER_REL = 5e-3  # founder's hand check is rounded to 3-4 s.f. (allowable 21.6)
AMD3 = BS8110()
ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
SECTION = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
C30 = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)


def _check(
    *,
    support: SupportCondition = "simply_supported",
    span_mm: float = 6000.0,
    section: BeamSection = SECTION,
    materials: BeamMaterials = C30,
    moment_kNm: float = 185.0,
    as_req_mm2: float = 936.0,
    as_prov_mm2: float = 942.0,
    as2_prov_mm2: float = 0.0,
    code: BS8110 = AMD3,
    location: str = "span1",
) -> DeflectionResult:
    return check_deflection(
        element_id="B1",
        location=location,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=materials,
        moment_Nmm=moment_kNm * 1e6,
        as_req_mm2=as_req_mm2,
        as_prov_mm2=as_prov_mm2,
        as2_prov_mm2=as2_prov_mm2,
        code=code,
    )


def _steps(result: DeflectionResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _num(step: CalcStep) -> float:
    assert isinstance(step.value, float)
    return step.value


# --- Verification: founder's hand check -------------------------------------------


def test_founder_hand_check_amd3() -> None:
    r = _check()
    s = _steps(r)
    assert _num(s["basic"]) == 20.0
    assert _num(s["m_bd2"]) == pytest.approx(2.115, rel=FOUNDER_REL)
    assert _num(s["fs"]) == pytest.approx(285.7, rel=FOUNDER_REL)
    assert r.mf_tension == pytest.approx(1.079, rel=FOUNDER_REL)
    assert r.mf_compression == 1.0
    assert r.allowable_ratio == pytest.approx(21.6, rel=FOUNDER_REL)
    assert r.actual_ratio == pytest.approx(11.1, rel=FOUNDER_REL)
    assert r.status == "pass"


def test_founder_hand_check_original_edition() -> None:
    r = _check(code=ORIGINAL)
    assert _num(_steps(r)["fs"]) == pytest.approx(304.7, rel=FOUNDER_REL)
    assert r.mf_tension == pytest.approx(1.026, rel=FOUNDER_REL)
    assert r.allowable_ratio == pytest.approx(20.5, rel=FOUNDER_REL)


# --- Verification: founder's Excel sheet ------------------------------------------


def test_founder_excel_beam_design_section_8() -> None:
    section = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=555.0, d2_mm=43.0)
    r = _check(
        section=section,
        materials=BeamMaterials(fcu_MPa=25.0, fy_MPa=460.0),
        moment_kNm=193.716,
        as_req_mm2=891.40373708671677,
        as_prov_mm2=942.47779607693792,
        as2_prov_mm2=402.12385965949352,
        code=ORIGINAL,
    )
    s = _steps(r)
    assert _num(s["basic"]) == 20.0  # E107
    assert _num(s["fs"]) == pytest.approx(290.04801369800913, rel=REL)  # E110
    assert r.mf_tension == pytest.approx(1.0699482956293842, rel=REL)  # E112
    assert _num(s["rho2"]) == pytest.approx(0.24151583162732346, rel=REL)  # E113
    assert r.mf_compression == pytest.approx(1.0745070652658439, rel=REL)  # E114
    assert r.allowable_ratio == pytest.approx(22.993340062458426, rel=REL)  # E115
    assert r.actual_ratio == pytest.approx(10.810810810810811, rel=REL)  # E116
    assert r.status == "pass"  # G116 "OK"


# --- Table 3.9 basic ratios -------------------------------------------------------


@pytest.mark.parametrize(
    ("support", "basic"), [("simply_supported", 20.0), ("continuous", 26.0), ("cantilever", 7.0)]
)
def test_rectangular_basic_ratios(support: SupportCondition, basic: float) -> None:
    r = _check(support=support, span_mm=3000.0)
    assert r.basic_ratio == basic


def test_flanged_narrow_web_uses_flanged_ratio_and_flange_width() -> None:
    # bw/b = 300/1200 = 0.25 ≤ 0.3 → 16. M/bd² = 185e6/(1200 × 540²) = 0.52869.
    # MFt = 0.55 + (477 - 285.669)/(120 × 1.42869) = 1.66600; allowable 16 × 1.666 = 26.656.
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=1200.0, hf_mm=150.0))
    r = _check(section=section)
    assert r.basic_ratio == 16.0
    assert _num(_steps(r)["m_bd2"]) == pytest.approx(0.528692, rel=REL)
    assert r.mf_tension == pytest.approx(1.666004, rel=REL)
    assert r.allowable_ratio == pytest.approx(26.656069, rel=REL)


def test_flanged_basic_ratio_is_interpolated() -> None:
    # bw/b = 0.5 → 16 + (20 - 16) × 0.2/0.7 = 17.142857.
    # M/bd² = 185e6/(600 × 540²) = 1.057385; MFt = 1.364570; allowable 23.392629.
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=600.0, hf_mm=150.0))
    r = _check(section=section)
    assert r.basic_ratio == pytest.approx(17.142857, rel=REL)
    assert r.allowable_ratio == pytest.approx(23.392629, rel=REL)


# A cantilever's flange (the slab on top) is in tension: rectangular 7 (founder,
# 2026-12-04; was the flanged 5.6).
@pytest.mark.parametrize(("support", "flanged"), [("continuous", 20.8), ("cantilever", 7.0)])
def test_flanged_basic_ratios(support: SupportCondition, flanged: float) -> None:
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=1500.0, hf_mm=150.0))
    assert _check(support=support, span_mm=3000.0, section=section).basic_ratio == flanged


def test_flanged_cantilever_uses_the_rectangular_ratio() -> None:
    # Founder (2026-12-04): the slab on top of a cantilever is in tension, so the
    # rectangular ratio 7 applies (was the flanged ratio interpolated in bw/b: 6.0 here).
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=600.0, hf_mm=150.0))
    r = _check(support="cantilever", span_mm=3000.0, section=section)
    assert r.basic_ratio == 7.0
    assert _steps(r)["basic"].formula == "rectangular, cantilever, flange in tension"


def test_flanged_web_ratio_equal_to_one_gives_rectangular_value() -> None:
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=300.0, hf_mm=150.0))
    assert _check(section=section).basic_ratio == pytest.approx(20.0, rel=1e-12)


# --- Cantilever -------------------------------------------------------------------


def test_cantilever_uses_web_width_with_flange_in_tension() -> None:
    # Cantilever 3 m, flange in tension → rectangular 7 (founder; was 5.6 for bw/b 0.25).
    # b = bw = 300 in M/bd² (2.114769), so MFt = 1.078872 as in the founder check;
    # allowable 7 × 1.078872 = 7.552104 (was 6.041683); actual 3000/540 = 5.5556.
    section = BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm=1200.0, hf_mm=150.0))
    r = _check(support="cantilever", span_mm=3000.0, section=section)
    s = _steps(r)
    assert _num(s["m_bd2"]) == pytest.approx(2.114769, rel=REL)
    assert r.allowable_ratio == pytest.approx(7.552104, rel=REL)
    assert s["span_limit"].check is not None and s["span_limit"].check.status == "pass"
    assert "span_factor" not in s
    assert r.status == "pass"


def test_cantilever_over_10_m_fails_and_asks_for_calculation() -> None:
    r = _check(support="cantilever", span_mm=12_000.0)
    s = _steps(r)
    assert list(s)[-1] == "span_limit"
    assert s["span_limit"].check is not None and s["span_limit"].check.status == "fail"
    assert "calculate deflection" in s["span_limit"].formula
    assert r.allowable_ratio is None and r.mf_tension is None and r.mf_compression is None
    assert r.status == "fail"


def test_cantilever_of_exactly_10_m_uses_span_depth_method() -> None:
    r = _check(support="cantilever", span_mm=10_000.0)
    assert r.allowable_ratio is not None


# --- Long spans (cl. 3.4.6.4) -----------------------------------------------------


def test_span_over_10_m_scales_basic_ratio() -> None:
    # 12 m: factor 10/12 = 0.83333; allowable 20 × 0.83333 × 1.078872 = 17.981199;
    # actual 12000/540 = 22.222 → fail.
    r = _check(span_mm=12_000.0)
    s = _steps(r)
    assert _num(s["span_factor"]) == pytest.approx(10 / 12, rel=1e-12)
    assert r.allowable_ratio == pytest.approx(17.981199, rel=REL)
    assert r.status == "fail"


def test_span_of_10_m_is_not_scaled() -> None:
    assert _num(_steps(_check(span_mm=10_000.0))["span_factor"]) == 1.0


# --- Modification factors ---------------------------------------------------------


def test_tension_factor_is_capped_at_2() -> None:
    # fs = 5/8 × 460 × 100/942 = 30.52; M/bd² = 10e6/(300 × 540²) = 0.11431;
    # raw 0.55 + 446.48/(120 × 1.01431) = 4.22 → 2.0.
    r = _check(moment_kNm=10.0, as_req_mm2=100.0)
    assert r.mf_tension == 2.0


def test_compression_factor_is_capped_at_1_5() -> None:
    # ρ' = 100 × 6000/(300 × 540) = 3.7037; 1 + 3.7037/6.7037 = 1.5525 → 1.5.
    r = _check(as2_prov_mm2=6000.0)
    assert _num(_steps(r)["rho2"]) == pytest.approx(3.703704, rel=REL)
    assert r.mf_compression == 1.5


def test_edition_changes_service_stress_by_5_8_over_2_3() -> None:
    fs_amd3 = _num(_steps(_check())["fs"])
    fs_orig = _num(_steps(_check(code=ORIGINAL))["fs"])
    assert fs_amd3 / fs_orig == pytest.approx((5 / 8) / (2 / 3), rel=1e-12)
    assert "5/8" in _steps(_check())["fs"].formula
    assert "2/3" in _steps(_check(code=ORIGINAL))["fs"].formula


def test_zero_moment() -> None:
    # M/bd² = 0; MFt = 0.55 + (477 - 285.669)/(120 × 0.9) = 2.3216 → 2.0.
    r = _check(moment_kNm=0.0)
    assert _num(_steps(r)["m_bd2"]) == 0.0
    assert r.mf_tension == 2.0


# --- Edge cases -------------------------------------------------------------------


def test_deflection_failure_on_shallow_beam() -> None:
    # b 300, d 250, L 6 m, M 100 kN·m, As,req = As,prov 1100: M/bd² = 5.3333, fs 287.5,
    # MFt = 0.55 + 189.5/(120 × 6.2333) = 0.803342; allowable 16.066845 < actual 24 → fail.
    section = BeamSection(b_mm=300.0, h_mm=300.0, d_mm=250.0, d2_mm=40.0)
    r = _check(section=section, moment_kNm=100.0, as_req_mm2=1100.0, as_prov_mm2=1100.0)
    s = _steps(r)
    assert r.mf_tension == pytest.approx(0.803342, rel=REL)
    assert r.allowable_ratio == pytest.approx(16.066845, rel=REL)
    assert r.actual_ratio == pytest.approx(24.0, rel=1e-12)
    assert s["actual"].check is not None and s["actual"].check.status == "fail"
    assert r.status == "fail"


def test_very_short_span_passes() -> None:
    r = _check(span_mm=500.0, moment_kNm=5.0, as_req_mm2=234.0, as_prov_mm2=402.0)
    assert r.actual_ratio == pytest.approx(500 / 540, rel=1e-12)
    assert r.status == "pass"


# --- Trace structure --------------------------------------------------------------


@pytest.mark.parametrize(
    ("support", "span_mm"),
    [("simply_supported", 6000.0), ("continuous", 12_000.0), ("cantilever", 12_000.0)],
)
def test_every_step_has_clause_group_and_unique_id(
    support: SupportCondition, span_mm: float
) -> None:
    r = _check(support=support, span_mm=span_mm)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "deflection"
        assert s.id.startswith("beam.B1.deflection.span1.")
        assert s.clause.startswith("BS 8110-1:1997")
        assert s.formula


def test_clause_text_carries_the_edition() -> None:
    assert _steps(_check())["basic"].clause == "BS 8110-1:1997 + Amd 3 (2007) Table 3.9"
    assert _steps(_check(code=ORIGINAL))["basic"].clause == "BS 8110-1:1997 Table 3.9"


def test_only_the_final_ratio_is_checked_for_a_simple_span() -> None:
    checked = [k for k, s in _steps(_check()).items() if s.check is not None]
    assert checked == ["actual"]


def test_steps_round_trip_through_schema() -> None:
    result = DesignResult.from_steps(_check(span_mm=12_000.0).steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- Input validation -------------------------------------------------------------


@pytest.mark.parametrize("span_mm", [0.0, -1.0, math.inf, math.nan])
def test_invalid_span_is_rejected(span_mm: float) -> None:
    with pytest.raises(DesignInputError):
        _check(span_mm=span_mm)


@pytest.mark.parametrize("moment_kNm", [-1.0, math.inf, math.nan])
def test_invalid_moment_is_rejected(moment_kNm: float) -> None:
    with pytest.raises(DesignInputError):
        _check(moment_kNm=moment_kNm)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"as_req_mm2": 0.0},
        {"as_prov_mm2": -1.0},
        {"as_prov_mm2": math.nan},
        {"as2_prov_mm2": -1.0},
        {"as2_prov_mm2": math.inf},
        {"location": "span 1"},
    ],
)
def test_invalid_inputs_are_rejected(kwargs: dict[str, float | str]) -> None:
    with pytest.raises(DesignInputError):
        _check(**kwargs)  # type: ignore[arg-type]


def test_unknown_support_is_rejected() -> None:
    with pytest.raises(DesignInputError):
        _check(support="propped")  # type: ignore[arg-type]


def test_empty_element_id_is_rejected() -> None:
    with pytest.raises(DesignInputError):
        check_deflection(
            element_id=" ",
            location="span1",
            support="simply_supported",
            span_mm=6000.0,
            section=SECTION,
            materials=C30,
            moment_Nmm=185e6,
            as_req_mm2=936.0,
            as_prov_mm2=942.0,
            as2_prov_mm2=0.0,
            code=AMD3,
        )
