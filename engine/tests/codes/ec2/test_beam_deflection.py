"""EN 1992-1-1 beam deflection by span/effective depth (spec 07 step 3a, unit 2.9).

Sources:
- Founder hand check 1 (2026-11-15): b 300, d 550, fck 30, fyk 500, L 6 m, simply
  supported (K 1.0), As,req 1147, As,prov 1473: ρ0 0.005477, ρ 0.006952 > ρ0 (7.16b),
  basic l/d 17.47, 310/σs 1.284, allowable 22.44, actual 10.91 ✓.
- Founder hand check 2: ρ = 0.5 %, fck 30, K 1.0 → Expr. (7.16a) basic l/d 20.52.
- Two independent sources (spec 07 §6 as amended): founder hand checks 1 and 2 plus the
  the Structville L-beam basic l/d (Expr. 7.16a), tested below.
- Other cases: independent hand calculations (0.1 %), values in the comments.
"""

import math

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.display import value_text
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.ec2 import EC2, EC2NationalAnnex
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_deflection import EC2DeflectionResult, EC2Support, check_deflection
from engine.design import DesignInputError
from engine.design.beam_geometry import BeamSection, Flange

REL = 1e-3
HAND_REL = 0.005  # founder hand check, 4 s.f.
UK = EC2()
CEN = EC2(CodeSettings(edition=EC2NationalAnnex.CEN.value))
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
T_BEAM = BeamSection(
    b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(bf_mm=1200.0, hf_mm=150.0)
)


def _check(
    section: BeamSection = FOUNDER,
    *,
    support: EC2Support = "simply_supported",
    span_mm: float = 6000.0,
    as_req: float = 1147.0,
    as_prov: float = 1473.0,
    as2_req: float = 0.0,
    partitions: bool = True,
    code: EC2 = UK,
) -> EC2DeflectionResult:
    return check_deflection(
        element_id="B1",
        location="span1",
        support=support,
        span_mm=span_mm,
        section=section,
        materials=C30_500,
        as_req_mm2=as_req,
        as_prov_mm2=as_prov,
        as2_req_mm2=as2_req,
        supports_brittle_partitions=partitions,
        code=code,
    )


def _steps(result: EC2DeflectionResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: EC2DeflectionResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


# --- founder hand checks --------------------------------------------------------------


def test_founder_hand_check_7_16b() -> None:
    r = _check()
    assert _value(r, "rho0") == pytest.approx(0.005477, rel=HAND_REL)
    assert _value(r, "rho") == pytest.approx(0.006952, rel=HAND_REL)
    assert _steps(r)["basic"].clause.endswith("Expr. (7.16b)")
    assert r.basic_ratio == pytest.approx(17.47, rel=HAND_REL)
    assert r.steel_factor == pytest.approx(1.284, rel=HAND_REL)
    assert r.allowable_ratio == pytest.approx(22.44, rel=HAND_REL)
    assert r.actual_ratio == pytest.approx(10.91, rel=HAND_REL)
    assert r.status == "pass"


def test_founder_hand_check_7_16a() -> None:
    r = _check(as_req=0.005 * 300 * 550)
    assert _steps(r)["basic"].clause.endswith("Expr. (7.16a)")
    assert r.basic_ratio == pytest.approx(20.52, rel=HAND_REL)


def test_display_text_matches_hand_check() -> None:
    steps = _steps(_check())

    def text(key: str) -> str:
        s = steps[key]
        return value_text(s.value, s.unit, s.decimals)

    assert text("rho0") == "0.005477"
    assert text("basic") == "17.5"
    assert text("steel_factor") == "1.28"
    assert text("allowable") == "22.4"
    assert text("actual") == "10.9"


# --- hand calculations ----------------------------------------------------------------


def test_compression_steel_raises_basic_ratio() -> None:
    # As 1800, As2 300: ρ 0.010909, ρ' 0.0018182;
    # 11 + 1.5√30 × 0.0054772 / 0.0090909 + (1/12)√30 × √(0.0018182/0.0054772) = 16.213
    r = _check(as_req=1800.0, as_prov=1963.0, as2_req=300.0)
    assert _value(r, "rho2") == pytest.approx(300 / 165000, rel=REL)
    assert r.basic_ratio == pytest.approx(16.213, rel=REL)
    assert r.basic_ratio > _check(as_req=1800.0, as_prov=1963.0).basic_ratio


def test_both_expressions_meet_at_rho0() -> None:
    # ρ = ρ0 (As 903.74): 7.16a gives 11 + 1.5√30 = 19.216
    r = _check(as_req=math.sqrt(30) * 1e-3 * 165000)
    assert _steps(r)["basic"].clause.endswith("Expr. (7.16a)")
    assert r.basic_ratio == pytest.approx(19.216, rel=REL)
    above = _check(as_req=math.sqrt(30) * 1e-3 * 165000 * (1 + 1e-9))
    assert _steps(above)["basic"].clause.endswith("Expr. (7.16b)")
    assert above.basic_ratio == pytest.approx(19.216, rel=REL)


@pytest.mark.parametrize(
    ("support", "k"),
    [("simply_supported", 1.0), ("end_span", 1.3), ("interior_span", 1.5), ("cantilever", 0.4)],
)
def test_structural_system_factor(support: EC2Support, k: float) -> None:
    r = _check(support=support)
    assert _value(r, "K") == k
    assert r.basic_ratio == pytest.approx(17.4734 * k, rel=REL)


def test_steel_factor_capped_at_1_5() -> None:
    # As,prov = 2 As,req: 500 / (500 × 0.5) = 2.0 → 1.5
    assert _check(as_prov=2 * 1147.0).steel_factor == 1.5


def test_flanged_span_uses_area_above_steel() -> None:
    # Ac,ref = 1200 × 150 + 300 × 400 = 300 000; As 1500 → ρ 0.005 → 7.16a 20.517;
    # bf/bw = 4: F = max(1 - 0.1 × 3, 0.8) = 0.8
    r = _check(T_BEAM, as_req=1500.0, as_prov=1500.0)
    assert _value(r, "ac_ref") == pytest.approx(300000.0)
    assert "PD 6687" in _steps(r)["rho"].clause
    assert r.basic_ratio == pytest.approx(20.517, rel=REL)
    assert _value(r, "flange_factor") == pytest.approx(0.8)
    assert r.allowable_ratio == pytest.approx(20.517 * 0.8, rel=REL)


@pytest.mark.parametrize(
    ("bf_mm", "factor"), [(300.0, 1.0), (600.0, 0.9), (900.0, 0.8), (1500.0, 0.8)]
)
def test_flange_factor_interpolates(bf_mm: float, factor: float) -> None:
    # Concrete Centre: F = 1 - 0.1 (bf/bw - 1) ≥ 0.8 for bf/bw = 1, 2, 3, 5
    section = BeamSection(
        b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(bf_mm=bf_mm, hf_mm=150.0)
    )
    step = _steps(_check(section))["flange_factor"]
    assert step.value == pytest.approx(factor)
    assert "Concrete Centre" in step.clause


def test_flanged_cantilever_uses_web_area() -> None:
    # bw d = 165 000; As 1500 → ρ 0.0090909; 0.4 × (11 + 1.5√30 × 0.0054772/0.0090909) = 6.38
    r = _check(T_BEAM, support="cantilever", span_mm=2000.0, as_req=1500.0, as_prov=1500.0)
    assert _value(r, "ac_ref") == pytest.approx(165000.0)
    assert "PD 6687" not in _steps(r)["rho"].clause
    assert r.basic_ratio == pytest.approx(6.38, rel=REL)
    # founder (2026-12-04): the flange of a cantilever is in tension, so no flange factor
    # (bf/bw = 4 would give 0.8); 310/σs = 1.0 (As,req = As,prov): allowable = basic
    assert "flange_factor" not in _steps(r)
    assert r.allowable_ratio == pytest.approx(r.basic_ratio, rel=1e-12)


def test_rectangular_section_has_no_flange_step() -> None:
    assert "flange_factor" not in _steps(_check())


def test_long_span_factor_with_partitions() -> None:
    # L 8 m > 7 m: 7/8 = 0.875
    r = _check(span_mm=8000.0)
    assert _value(r, "span_factor") == pytest.approx(0.875)
    assert r.allowable_ratio == pytest.approx(17.4734 * 1.28422 * 0.875, rel=REL)


def test_long_span_factor_without_partitions() -> None:
    r = _check(span_mm=8000.0, partitions=False)
    assert _value(r, "span_factor") == 1.0
    assert "no partitions" in _steps(r)["span_factor"].substituted


def test_span_of_exactly_7_m_gets_no_reduction() -> None:
    assert _value(_check(span_mm=7000.0), "span_factor") == 1.0


def test_40k_limit_governs_a_lightly_reinforced_section() -> None:
    # As,req 165 (ρ 0.001), As,prov 226: 7.16a basic 222.04, × 310/σs 1.3697 = 304.13
    # > 40K = 40 → allowable 40
    r = _check(as_req=165.0, as_prov=226.0)
    assert r.basic_ratio == pytest.approx(222.04, rel=REL)
    assert _value(r, "allowable_uncapped") == pytest.approx(304.13, rel=REL)
    assert r.allowable_ratio == 40.0
    assert "40K" in _steps(r)["allowable"].clause
    assert _steps(r)["actual"].check is not None
    end_span = _check(support="end_span", as_req=165.0, as_prov=226.0)
    assert end_span.allowable_ratio == pytest.approx(52.0)


def test_40k_limit_not_shown_where_it_does_not_govern() -> None:
    steps = _steps(_check())
    assert "allowable_uncapped" not in steps
    assert "40K" not in steps["allowable"].clause


def test_cantilever_over_7_m_asks_for_calculated_deflection() -> None:
    r = _check(support="cantilever", span_mm=8000.0, as_req=1500.0, as_prov=1500.0)
    note = _steps(r)["cantilever_long"]
    assert note.value == "calculate deflection"
    assert note.check is None
    assert "cl. 7.4.3" in note.clause
    assert "span exceeds 7 m" in note.substituted


def test_no_long_cantilever_note_up_to_7_m_or_for_spans() -> None:
    assert "cantilever_long" not in _steps(_check(support="cantilever", span_mm=7000.0))
    assert "cantilever_long" not in _steps(_check(span_mm=8000.0))


def test_shallow_beam_fails_deflection() -> None:
    # b 300, d 300, As,req 1500, As,prov 1570: ρ 0.016667, basic 13.700, 310/σs 1.0467,
    # allowable 14.34 < actual 6000/300 = 20.0
    shallow = BeamSection(b_mm=300.0, h_mm=350.0, d_mm=300.0, d2_mm=50.0)
    r = _check(shallow, as_req=1500.0, as_prov=1570.0)
    assert r.basic_ratio == pytest.approx(13.700, rel=REL)
    assert r.allowable_ratio == pytest.approx(14.339, rel=REL)
    assert r.actual_ratio == pytest.approx(20.0)
    assert r.status == "fail"


def test_very_short_span_passes() -> None:
    r = _check(span_mm=500.0)
    assert r.actual_ratio == pytest.approx(500 / 550)
    assert r.status == "pass"


def test_cen_same_numbers_with_its_annex() -> None:
    uk, cen = _check(), _check(code=CEN)
    assert [s.value for s in uk.steps] == [s.value for s in cen.steps]
    assert all("UK NA" not in s.clause for s in cen.steps)


# --- trace shape ----------------------------------------------------------------------


@pytest.mark.parametrize("section", [FOUNDER, T_BEAM])
def test_every_step_has_clause_group_and_unique_id(section: BeamSection) -> None:
    r = _check(section, span_mm=8000.0, as2_req=100.0)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "deflection"
        assert s.id.startswith("beam.B1.deflection.span1.")
        assert "EN 1992-1-1" in s.clause and "UK NA" in s.clause


def test_only_the_span_depth_check_is_a_check_and_not_a_strength_check() -> None:
    checks = [s for s in _check().steps if s.check]
    assert [s.id.rsplit(".", 1)[1] for s in checks] == ["actual"]
    assert checks[0].check is not None and not checks[0].check.strength


def test_no_bs8110_terms() -> None:
    for s in [*_check(T_BEAM, as2_req=100.0).steps, *_check(span_mm=8000.0).steps]:
        text = " ".join([s.title, s.clause, s.formula, s.substituted])
        for term in ("fcu", "fy ", "MFt", "MFc", "BS 8110", "Table 3.9", "βb"):
            assert term not in text, (term, s.id)


def test_schema_round_trip() -> None:
    result = DesignResult.from_steps(_check(T_BEAM, as2_req=100.0).steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- input validation -----------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"element_id": ""},
        {"location": "span 1"},
        {"support": "continuous"},
        {"span_mm": 0.0},
        {"as_req_mm2": 0.0},
        {"as_prov_mm2": math.nan},
        {"as2_req_mm2": -1.0},
    ],
)
def test_invalid_inputs_raise(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {
        "element_id": "B1",
        "location": "span1",
        "support": "simply_supported",
        "span_mm": 6000.0,
        "section": FOUNDER,
        "materials": C30_500,
        "as_req_mm2": 1147.0,
        "as_prov_mm2": 1473.0,
        "code": UK,
    }
    args.update(kwargs)
    with pytest.raises(DesignInputError):
        check_deflection(**args)  # type: ignore[arg-type]


def test_compression_steel_not_less_than_tension_is_ignored() -> None:
    # As2 1200 ≥ As 1147 (ρ' ≥ ρ): Expr. (7.16b) with ρ' = 0 → 17.473, as without As2
    r = _check(as2_req=1200.0)
    assert r.basic_ratio == pytest.approx(17.4734, rel=REL)
    assert "ρ' ≥ ρ: taken as 0" in _steps(r)["basic"].substituted


def test_published_structville_basic_ratio_7_16a() -> None:
    # Structville, "Design of reinforced concrete beams" (2020), L-beam end span: fck 25,
    # K 1.3, ρ = 402 / (895 × 399) = 0.0011257 < ρ0 0.005:
    # l/d = 1.3 (11 + 33.313 + 102.158) = 190.41. The page takes ρ on beff d with As,prov;
    # a rectangular 895 × 399 section with As 402 reproduces that ρ here. (The page's
    # allowable 275.4 applies no 40K limit and an uncapped 310/σs 1.808; the engine caps
    # both under the UK NA.)
    section = BeamSection(b_mm=895.0, h_mm=450.0, d_mm=399.0, d2_mm=50.0)
    r = check_deflection(
        element_id="B1",
        location="span1",
        support="end_span",
        span_mm=3825.0,
        section=section,
        materials=EC2BeamMaterials(fck_MPa=25.0, fyk_MPa=460.0),
        as_req_mm2=402.0,
        as_prov_mm2=402.0,
        code=UK,
    )
    assert _value(r, "rho") == pytest.approx(0.0011257, rel=0.02)
    assert r.basic_ratio == pytest.approx(190.4123, rel=0.02)
    assert r.actual_ratio == pytest.approx(9.5864, rel=0.02)
    assert r.allowable_ratio == pytest.approx(40 * 1.3)
