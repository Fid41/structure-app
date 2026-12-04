"""EN 1992-1-1 beam detailing (spec 07 step 3b, unit 2.9).

Sources:
- Founder hand check (2026-11-15): b 300, h 600, d 550, fck 30, fyk 500, cover 30, links
  10, dg 20, As,req 1147, quasi-permanent ratio 0.6: fctm 2.90, As,min 249, bars 4Y20 =
  1257 (6Y16 fails spacing 24.8 < 25), clear spacing 46.7 (c/c 66.7), σs 238,
  smax ≈ 202 (Table 7.3N interpolated) ✓.
- Structville, "Design of reinforced concrete beams" (2020), L-beam span, bw 230,
  beff 895, d 399, fck 25, fyk 460: fctm 2.5649, As,min = 0.26 × fctm/fyk × bw × d = 133.04
  mm² (bt = bw, flange in compression); 0.0013 bw d = 119.30. hf not given (150 assumed,
  As,min does not depend on it). The page's later "As,min = 168.587" contradicts its own
  133.04 and is not used.
- Other cases: independent hand calculations (0.1 %), values in the comments.
"""

import math
from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.ec2 import EC2, EC2NationalAnnex
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import (
    EC2DetailingInputs,
    EC2DetailingResult,
    check_detailing,
)
from engine.design import DesignInputError
from engine.design.beam_geometry import BeamSection, Face, Flange
from engine.detailing.bars import BarArrangement

REL = 1e-3
HAND_REL = 0.005
UK = EC2()
CEN = EC2(CodeSettings(edition=EC2NationalAnnex.CEN.value))
C30_500 = EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=500.0)
FOUNDER = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
INPUTS = EC2DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0)
T_BEAM = BeamSection(
    b_mm=300.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0, flange=Flange(bf_mm=1200.0, hf_mm=150.0)
)


def _detail(
    *,
    as_req: float = 1147.0,
    as2_req: float = 0.0,
    face: Face = "sagging",
    section: BeamSection = FOUNDER,
    materials: EC2BeamMaterials = C30_500,
    inputs: EC2DetailingInputs = INPUTS,
    ratio: float = 0.6,
    code: EC2 = UK,
    tension_bars: BarArrangement | None = None,
) -> EC2DetailingResult:
    return check_detailing(
        element_id="B1",
        location="span1",
        face=face,
        section=section,
        materials=materials,
        inputs=inputs,
        as_req_mm2=as_req,
        as2_req_mm2=as2_req,
        quasi_permanent_ratio=ratio,
        code=code,
        tension_bars=tension_bars,
    )


def _steps(result: EC2DetailingResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _value(result: EC2DetailingResult, key: str) -> float:
    value = _steps(result)[key].value
    assert isinstance(value, float)
    return value


def _status(result: EC2DetailingResult, key: str) -> str:
    check = _steps(result)[key].check
    assert check is not None
    return check.status


# --- sources --------------------------------------------------------------------------


FOUNDER_BARS = BarArrangement(4, 20.0)  # the arrangement of the founder hand check


def test_founder_hand_check() -> None:
    r = _detail(tension_bars=FOUNDER_BARS)
    assert _value(r, "fctm") == pytest.approx(2.90, rel=HAND_REL)
    assert _value(r, "as_min") == pytest.approx(249.0, rel=HAND_REL)
    assert r.as_design_mm2 == 1147.0
    assert r.tension_bars == BarArrangement(4, 20.0)
    assert _steps(r)["bars"].value == "4Y20"
    assert r.as_prov_mm2 == pytest.approx(1257.0, rel=HAND_REL)
    assert _value(r, "spacing_min") == pytest.approx(46.7, rel=HAND_REL)
    assert _value(r, "sigma_s") == pytest.approx(238.0, rel=HAND_REL)
    assert _value(r, "crack_spacing_max") == pytest.approx(202.0, rel=HAND_REL)
    assert _value(r, "spacing_crack") == pytest.approx(66.7, rel=HAND_REL)
    assert r.status == "pass"


def test_automatic_selection_prefers_fewer_bars_within_1_2() -> None:
    # As,req 1147: smallest valid 4Y20 (1256.6); 3Y25 (1472.6 ≤ 1.2 × 1256.6 = 1508.0) has
    # fewer bars → 3Y25.
    r = _detail()
    assert r.tension_bars == BarArrangement(3, 25.0)
    assert r.status == "pass"


def test_founder_6y16_fails_minimum_spacing() -> None:
    # (220 - 6 × 16) / 5 = 24.8 < max(16, 25, 20) = 25
    r = _detail(tension_bars=BarArrangement(6, 16.0))
    assert _value(r, "spacing_min") == pytest.approx(24.8)
    assert _status(r, "spacing_min") == "fail"


def test_published_structville_minimum_steel_uses_web_width() -> None:
    l_beam = BeamSection(
        b_mm=230.0,
        h_mm=450.0,
        d_mm=399.0,
        d2_mm=50.0,
        flange=Flange(bf_mm=895.0, hf_mm=150.0, kind="L"),
    )
    r = _detail(
        section=l_beam,
        materials=EC2BeamMaterials(fck_MPa=25.0, fyk_MPa=460.0),
        inputs=EC2DetailingInputs(cover_mm=35.0, link_diameter_mm=8.0, aggregate_mm=20.0),
        as_req=241.7,
    )
    assert _value(r, "fctm") == pytest.approx(2.5649, rel=0.02)
    assert _value(r, "as_min") == pytest.approx(133.04, rel=0.02)
    assert "bw" in _steps(r)["as_min"].formula


# --- minimum and maximum steel --------------------------------------------------------


def test_0_0013_governs_for_low_strength() -> None:
    # fck 20: fctm 2.2104, 0.26 × 2.2104 / 500 = 0.0011494 < 0.0013 → 0.0013 × 300 × 550
    r = _detail(materials=EC2BeamMaterials(fck_MPa=20.0, fyk_MPa=500.0), as_req=100.0)
    assert _value(r, "as_min") == pytest.approx(214.5, rel=REL)
    assert r.as_design_mm2 == pytest.approx(214.5, rel=REL)


def test_minimum_steel_governs_bar_selection() -> None:
    r = _detail(as_req=100.0)
    assert r.as_design_mm2 == pytest.approx(248.517, rel=REL)
    assert r.as_prov_mm2 >= r.as_design_mm2


def test_hogging_flanged_uses_web_width_until_bt_is_settled() -> None:
    # Founder (2026-12-04): bt = bw with the flange in tension too, until EC2 cl. 9.2.1.1 bt
    # is settled against a source (literal bt = bf = 1200 gave 994.07; open item):
    # 0.26 × 2.8965 / 500 × 300 × 550 = 248.517
    r = _detail(section=T_BEAM, face="hogging")
    assert _value(r, "as_min") == pytest.approx(248.517, rel=REL)
    assert "bw (flange in tension" in _steps(r)["as_min"].formula


def test_sagging_flanged_uses_web_width() -> None:
    assert _value(_detail(section=T_BEAM), "as_min") == pytest.approx(248.517, rel=REL)


def test_maximum_steel_exceeded() -> None:
    # b 600, h 300, d 250: Ac 180 000, 0.04 Ac = 7200; As 7300 → 6Y40 = 7540 > 7200
    # Cover 40: bond cover allows φ ≤ 40 + 10 - 10 = 40
    wide = BeamSection(b_mm=600.0, h_mm=300.0, d_mm=250.0, d2_mm=50.0)
    inputs = EC2DetailingInputs(cover_mm=40.0, link_diameter_mm=10.0, aggregate_mm=20.0)
    r = _detail(section=wide, as_req=7300.0, inputs=inputs)
    assert r.tension_bars == BarArrangement(6, 40.0)
    assert _steps(r)["as_max"].check is not None
    assert _value(r, "as_max") == pytest.approx(7539.8, rel=REL)
    assert _status(r, "as_max") == "fail"


def test_no_single_layer_fits() -> None:
    r = _detail(as_req=6000.0)
    assert r.tension_bars is None
    assert _value(r, "as_prov") == 0.0
    assert _status(r, "as_prov") == "fail"
    assert "none fits" in _steps(r)["as_prov"].substituted
    assert "sigma_s" not in _steps(r) and "as_max" not in _steps(r)
    assert r.status == "fail"


# --- spacing --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bars", "aggregate", "minimum"),
    [
        (BarArrangement(3, 20.0), 20.0, 25.0),  # dg + 5
        (BarArrangement(3, 32.0), 20.0, 32.0),  # φ
        (BarArrangement(3, 16.0), 10.0, 20.0),  # 20 mm
    ],
)
def test_minimum_clear_spacing(bars: BarArrangement, aggregate: float, minimum: float) -> None:
    inputs = EC2DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=aggregate)
    step = _steps(_detail(inputs=inputs, tension_bars=bars))["spacing_min"]
    assert step.check is not None and step.check.limit == minimum


def test_crack_spacing_capped_at_300() -> None:
    # ratio 0.3: σs = 434.78 × 0.3 × 1147 / 1256.6 = 119.05 < 160 → 300
    r = _detail(ratio=0.3, tension_bars=FOUNDER_BARS)
    assert _value(r, "sigma_s") == pytest.approx(119.05, rel=REL)
    assert _value(r, "crack_spacing_max") == 300.0


def test_crack_spacing_at_a_table_row() -> None:
    # σs 280 → 150: As,req = 280 × 1256.6 / (434.78 × 0.6) = 1348.8 with given 4Y20
    as_req = 280 * BarArrangement(4, 20.0).area_mm2 / (500 / 1.15 * 0.6)
    r = _detail(as_req=as_req, tension_bars=BarArrangement(4, 20.0))
    assert _value(r, "crack_spacing_max") == pytest.approx(150.0, rel=REL)


def test_crack_stress_above_360_fails() -> None:
    # ratio 1.0, As,req 1250, 4Y20: σs = 434.78 × 1250 / 1256.6 = 432.5 > 360
    r = _detail(as_req=1250.0, ratio=1.0, tension_bars=BarArrangement(4, 20.0))
    assert _value(r, "sigma_s") == pytest.approx(432.5, rel=REL)
    assert _value(r, "crack_spacing_max") == 0.0
    assert _status(r, "spacing_crack") == "fail"


def test_crack_spacing_limits_bar_selection() -> None:
    # σs at selection = 434.78 × 0.6 = 260.9 → smax 173.9 c/c. Wide web b 1000, As 600:
    # 3Y16 (603) has c/c (920 - 16)/2 + 16 = 468 > 173.9, so more bars are chosen.
    wide = BeamSection(b_mm=1000.0, h_mm=600.0, d_mm=550.0, d2_mm=50.0)
    r = _detail(section=wide, as_req=600.0)
    assert _status(r, "spacing_crack") == "pass"
    assert r.tension_bars is not None and r.tension_bars.count > 3


# --- compression, cover, bars ---------------------------------------------------------


def test_compression_bars_without_minimum() -> None:
    # As2 400: 4Y12 = 452 (3 bars preferred: 3Y12 = 339 too small, 3Y16 = 603 larger)
    r = _detail(as2_req=400.0)
    assert r.compression_bars == BarArrangement(4, 12.0)
    steps = _steps(r)
    assert {"bars2", "as2_prov", "spacing2_min", "as2_max"} <= set(steps)
    assert "as2_min" not in steps and "sigma_s2" not in steps
    assert _status(r, "as2_prov") == "pass"


def test_cover_checks_fail_for_thin_cover() -> None:
    # c 15, link 8, 4Y20: bond 15 + 8 = 23 < 20 + 10; links 15 < max(8, 10) + 10 = 20
    inputs = EC2DetailingInputs(cover_mm=15.0, link_diameter_mm=8.0, aggregate_mm=20.0)
    r = _detail(inputs=inputs, tension_bars=BarArrangement(4, 20.0))
    assert _value(r, "cover_bond") == 23.0
    assert _status(r, "cover_bond") == "fail"
    assert _status(r, "cover_link") == "fail"


def test_cover_uses_deviation_allowance() -> None:
    inputs = EC2DetailingInputs(
        cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, delta_c_dev_mm=5.0
    )
    # 4Y20: φ + Δcdev = 20 + 5
    step = _steps(_detail(inputs=inputs, tension_bars=FOUNDER_BARS))["cover_bond"]
    assert step.check is not None and step.check.limit == 25.0


def test_durability_is_an_info_step() -> None:
    step = _steps(_detail())["cover_durability"]
    assert step.check is None
    assert "BS 8500" in step.clause


def test_engineer_bars_are_checked() -> None:
    r = _detail(tension_bars=BarArrangement(3, 25.0))
    assert _steps(r)["bars"].formula == "engineer's arrangement, checked below"
    assert r.as_prov_mm2 == pytest.approx(1472.6, rel=REL)


def test_engineer_bars_too_small_fail() -> None:
    r = _detail(tension_bars=BarArrangement(2, 16.0))
    assert _status(r, "as_prov") == "fail"


@pytest.mark.parametrize("mark", ["Y", "H", "T"])
def test_bar_mark_setting(mark: str) -> None:
    inputs = EC2DetailingInputs(
        cover_mm=30.0,
        link_diameter_mm=10.0,
        aggregate_mm=20.0,
        bar_mark=mark,  # type: ignore[arg-type]
    )
    assert _steps(_detail(inputs=inputs))["bars"].value == f"3{mark}25"


def test_cen_same_numbers_with_its_annex() -> None:
    uk, cen = _detail(), _detail(code=CEN)
    assert [s.value for s in uk.steps] == [s.value for s in cen.steps]
    assert all("UK NA" not in s.clause for s in cen.steps)


# --- trace shape ----------------------------------------------------------------------


def test_every_step_has_clause_group_and_unique_id() -> None:
    r = _detail(as2_req=400.0)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "detailing"
        assert s.id.startswith("beam.B1.detailing.span1.")
        assert "EN 1992-1-1" in s.clause


def test_no_check_is_a_strength_check() -> None:
    assert not any(s.check and s.check.strength for s in _detail().steps)


def test_no_bs8110_terms() -> None:
    for s in _detail(as2_req=400.0, section=T_BEAM, face="hogging").steps:
        text = " ".join([s.title, s.clause, s.formula, s.substituted])
        for term in ("fcu", "fy ", "Table 3.25", "Table 3.28", "Table 3.3", "hagg", "BS 8110"):
            assert term not in text, (term, s.id)


def test_schema_round_trip() -> None:
    result = DesignResult.from_steps(_detail(as2_req=400.0).steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- input validation -----------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"element_id": " "},
        {"location": "span 1"},
        {"face": "up"},
        {"as_req_mm2": -1.0},
        {"as2_req_mm2": math.nan},
        {"quasi_permanent_ratio": 0.0},
        {"quasi_permanent_ratio": 1.2},
        {"materials": EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=350.0)},
        {"materials": EC2BeamMaterials(fck_MPa=30.0, fyk_MPa=650.0)},
        {"inputs": EC2DetailingInputs(cover_mm=140.0, link_diameter_mm=10.0, aggregate_mm=20.0)},
    ],
)
def test_invalid_inputs_raise(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {
        "element_id": "B1",
        "location": "span1",
        "face": "sagging",
        "section": FOUNDER,
        "materials": C30_500,
        "inputs": INPUTS,
        "as_req_mm2": 1147.0,
        "as2_req_mm2": 0.0,
        "quasi_permanent_ratio": 0.6,
        "code": UK,
    }
    args.update(kwargs)
    with pytest.raises(DesignInputError):
        check_detailing(**args)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [{"cover_mm": 0.0}, {"delta_c_dev_mm": -1.0}, {"bar_mark": "B"}, {"aggregate_mm": math.inf}],
)
def test_invalid_detailing_inputs_raise(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {"cover_mm": 30.0, "link_diameter_mm": 10.0, "aggregate_mm": 20.0}
    args.update(kwargs)
    with pytest.raises(DesignInputError):
        EC2DetailingInputs(**args)  # type: ignore[arg-type]


def test_bar_selection_keeps_bars_within_bond_cover() -> None:
    # Founder (2026-11-15): φ ≤ c + φlink - Δcdev. As 2400:
    # cover 30 → φ ≤ 30: 3Y32 excluded; 5Y25 clear (220 - 125)/4 = 23.75 < 25, 4Y25 too
    # small, 8Y20 clear 8.6 → no single layer fits; mixed sizes give less than 2400; two
    # layers (spec 18 step 4): fewest bars 3Y25 / 2Y25 = 5 × 490.9 = 2454.4 mm², all ≤ Y25.
    # cover 40 → φ ≤ 40: 3Y32 = 2412.7 (clear (200 - 96)/2 = 52), bond 50 ≥ 42 ✓.
    tight = _detail(as_req=2400.0)
    assert tight.tension_bars == BarArrangement(3, 25.0, layer2=BarArrangement(2, 25.0))
    assert tight.tension_bars.largest_mm <= 30.0
    assert _status(tight, "layer_gap") == "pass"  # 25 ≥ max(25, 20 + 5, 20)
    cover_40 = EC2DetailingInputs(cover_mm=40.0, link_diameter_mm=10.0, aggregate_mm=20.0)
    roomy = _detail(as_req=2400.0, inputs=cover_40)
    assert roomy.tension_bars == BarArrangement(3, 32.0)
    assert _status(roomy, "cover_bond") == "pass"


def test_bond_cover_limit_is_stated_in_the_bars_step() -> None:
    assert "≤ c + φlink - Δcdev = 30 mm (bond cover)" in _steps(_detail())["bars"].formula


def test_thin_cover_leaves_no_size_that_fits() -> None:
    # c 15 + φlink 8 - Δcdev 10 = 13: only Y12 allowed; 1147 mm² needs 11Y12, too tight in
    # one layer; with the layer gap 20 mm < max(12, 20 + 5, 20) = 25 no second layer either.
    inputs = EC2DetailingInputs(
        cover_mm=15.0, link_diameter_mm=8.0, aggregate_mm=20.0, layer_gap_mm=20.0
    )
    r = _detail(inputs=inputs)
    assert r.tension_bars is None
    assert "no arrangement of Y12-Y12" in _steps(r)["as_prov"].formula
    # with the default 25 mm gap two layers fit: 6Y12 / 5Y12 = 11 × 113.1 = 1244.1 mm²
    roomy = _detail(inputs=replace(inputs, layer_gap_mm=25.0))
    assert roomy.tension_bars == BarArrangement(6, 12.0, layer2=BarArrangement(5, 12.0))


def test_no_stock_size_within_the_cover() -> None:
    # Δcdev 15: 15 + 8 - 15 = 8 < Y12 minimum
    inputs = EC2DetailingInputs(
        cover_mm=15.0, link_diameter_mm=8.0, aggregate_mm=20.0, delta_c_dev_mm=15.0
    )
    r = _detail(inputs=inputs)
    assert r.tension_bars is None
    assert "no stock size" in _steps(r)["as_prov"].formula


# --- two layers (spec 18 step 4) ------------------------------------------------------


def test_two_layers_gap_against_max_phi_dg_plus_5_20() -> None:
    # 3Y25 / 2Y16: minimum gap max(25, 20 + 5, 20) = 25; the 25 mm setting passes, 24 fails
    bars = BarArrangement(3, 25.0, layer2=BarArrangement(2, 16.0))
    r = _detail(as_req=1800.0, tension_bars=bars)
    assert _value(r, "layer_gap") == 25.0 and _status(r, "layer_gap") == "pass"
    tight = _detail(as_req=1800.0, tension_bars=bars, inputs=replace(INPUTS, layer_gap_mm=24.0))
    assert _status(tight, "layer_gap") == "fail"
    # the cover/bond check uses the largest bar
    assert _steps(r)["cover_bond"].check is not None
