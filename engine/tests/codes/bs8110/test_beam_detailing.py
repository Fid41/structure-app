"""BS 8110-1 beam detailing (spec 04 step 3b, unit 2.5b).

Sources:
- Founder's hand check (2026-11-12): fy 460, b 300, h 600, cover 30, Y10 links, hagg 20,
  As,req 936 → As,min 234, As,max 7200, 3Y20 (942), clear spacing 80 mm (min 25,
  max 160) ✓. Table 3.28 corrected from the founder's copy (docs/verification/
  bs8110-tables.md, 2026-12-04): fy 460 at 0 % is 155 (was 160), fy 250 is 280 (was 300).
- Durability is edition-aware (founder, 2026-11-12): Table 3.3 under "1997 original";
  an info step (BS 8500, not automated) under "Amd 3 (2007)".
- Other cases: hand calculations from Tables 3.3, 3.25, 3.28 and cl. 3.12.6.1, 3.12.11.1,
  arithmetic beside each test.
"""

import math
from dataclasses import replace

import pytest

from engine.calc_trace import CalcStep, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes import CodeSettings
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, Flange
from engine.codes.bs8110.beam_detailing import (
    DetailingInputs,
    DetailingResult,
    Exposure,
    check_detailing,
)
from engine.design import DesignInputError
from engine.detailing.bars import BarArrangement, BarMark

REL = 1e-6
AMD3 = BS8110()
ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
SECTION = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
C30 = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)
INPUTS = DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, exposure="mild")
# The hand calcs below were made when Y10 main bars were allowed; they keep that setting.
# The beam default (Y12 minimum, founder 2026-11-14) is tested separately.
Y10_INPUTS = replace(INPUTS, min_main_bar_mm=10.0)


def _detail(
    *,
    as_req_mm2: float = 936.0,
    as2_req_mm2: float = 0.0,
    face: Face = "sagging",
    section: BeamSection = SECTION,
    materials: BeamMaterials = C30,
    inputs: DetailingInputs = INPUTS,
    code: BS8110 = AMD3,
    tension_bars: BarArrangement | None = None,
) -> DetailingResult:
    return check_detailing(
        element_id="B1",
        location="span1",
        face=face,
        section=section,
        materials=materials,
        inputs=inputs,
        as_req_mm2=as_req_mm2,
        as2_req_mm2=as2_req_mm2,
        code=code,
        tension_bars=tension_bars,
    )


def _steps(result: DetailingResult) -> dict[str, CalcStep]:
    return {s.id.rsplit(".", 1)[1]: s for s in result.steps}


def _num(step: CalcStep) -> float:
    assert isinstance(step.value, float | int)
    return float(step.value)


def _limit(step: CalcStep) -> float:
    assert step.check is not None
    return step.check.limit


def _status(step: CalcStep) -> str:
    assert step.check is not None
    return step.check.status


def _flanged(bf_mm: float, kind: str = "T") -> BeamSection:
    return BeamSection(300.0, 600.0, 540.0, 50.0, Flange(bf_mm, 150.0, kind))  # type: ignore[arg-type]


# --- Verification: founder's hand check -------------------------------------------


def test_founder_hand_check() -> None:
    r = _detail()
    s = _steps(r)
    assert _num(s["as_min"]) == pytest.approx(234.0, rel=REL)
    assert _num(s["as_design"]) == 936.0
    assert r.tension_bars == BarArrangement(3, 20.0)
    assert s["bars"].value == "3Y20"
    assert r.as_prov_mm2 == pytest.approx(942.477796, rel=REL)
    assert _limit(s["as_max"]) == pytest.approx(7200.0, rel=REL)
    assert _num(s["spacing_min"]) == pytest.approx(80.0, rel=REL)
    assert _limit(s["spacing_min"]) == 25.0
    assert _limit(s["spacing_max"]) == 155.0
    assert r.compression_bars is None and r.as2_prov_mm2 == 0.0
    assert r.status == "pass"


# --- Minimum steel (Table 3.25) ---------------------------------------------------


def test_minimum_steel_governs() -> None:
    # As 100 < As,min 234 → design 234 → 3Y10 (235.6), gap (220 - 30)/2 = 95.
    r = _detail(as_req_mm2=100.0, inputs=Y10_INPUTS)
    assert r.as_design_mm2 == pytest.approx(234.0, rel=REL)
    assert r.tension_bars == BarArrangement(3, 10.0)
    assert r.status == "pass"


def test_zero_flexural_steel_gives_minimum_steel() -> None:
    assert _detail(as_req_mm2=0.0).as_design_mm2 == pytest.approx(234.0, rel=REL)


@pytest.mark.parametrize(
    ("bf_mm", "face", "kind", "as_min"),
    [
        (1200.0, "sagging", "T", 324.0),  # bw/b 0.25 < 0.4: 0.18 % × 300 × 600
        (600.0, "sagging", "T", 234.0),  # bw/b 0.5 ≥ 0.4: 0.13 % × 300 × 600
        (1200.0, "hogging", "T", 468.0),  # T flange in tension: 0.26 % × 300 × 600
        (1200.0, "hogging", "L", 360.0),  # L flange in tension: 0.20 % × 300 × 600
    ],
)
def test_flanged_minimum_tension_steel(bf_mm: float, face: Face, kind: str, as_min: float) -> None:
    r = _detail(as_req_mm2=100.0, face=face, section=_flanged(bf_mm, kind))
    assert _num(_steps(r)["as_min"]) == pytest.approx(as_min, rel=REL)


def test_mild_steel_columns() -> None:
    # fy 250: 0.24 % × 300 × 600 = 432; max clear 280 (Table 3.28, 0 %); bars labelled R.
    # 4R12 452 (gap (220 - 48)/3 = 57) beats 6R10 471 and 3R16 603.
    r = _detail(as_req_mm2=100.0, materials=BeamMaterials(30.0, 250.0))
    s = _steps(r)
    assert _num(s["as_min"]) == pytest.approx(432.0, rel=REL)
    assert _limit(s["spacing_max"]) == 280.0
    assert s["bars"].value == "4R12"


# --- Compression steel ------------------------------------------------------------


def test_compression_steel_minimum_and_bars() -> None:
    # As' 300 < 0.2 % × 300 × 600 = 360. Smallest valid 5Y10 (392.7); 4Y12 (452.4 ≤ 1.2 ×
    # 392.7 = 471.2) has fewer bars → 4Y12 (gap (220 - 48)/3 = 57.3 ≥ 25); 3Y16 (603) > 471.2.
    # No maximum spacing for compression bars.
    r = _detail(as2_req_mm2=300.0, inputs=Y10_INPUTS)
    s = _steps(r)
    assert _num(s["as2_min"]) == pytest.approx(360.0, rel=REL)
    assert r.compression_bars == BarArrangement(4, 12.0)
    assert _status(s["as2_prov"]) == "pass"
    assert "spacing2_min" in s and "spacing2_max" not in s
    assert _status(s["as2_max"]) == "pass"


@pytest.mark.parametrize(
    ("face", "as2_min"),
    [("sagging", 720.0), ("hogging", 360.0)],  # 0.4 % × 1200 × 150; 0.2 % × 300 × 600
)
def test_flanged_minimum_compression_steel(face: Face, as2_min: float) -> None:
    r = _detail(as2_req_mm2=100.0, face=face, section=_flanged(1200.0))
    assert _num(_steps(r)["as2_min"]) == pytest.approx(as2_min, rel=REL)


def test_no_compression_steps_when_not_required() -> None:
    assert not any(k.startswith(("as2", "bars2", "spacing2")) for k in _steps(_detail()))


# --- Maximum steel and fit --------------------------------------------------------


def test_maximum_steel_exceeded() -> None:
    # b 600, h 300: Ac 180000, 4 % = 7200. As,req 7300 → 6Y40 (7539.8; gap
    # (520 - 240)/5 = 56 ≥ 40); 10Y32 gap 22 < 32. 7539.8 > 7200 → fail.
    section = BeamSection(b_mm=600.0, h_mm=300.0, d_mm=240.0, d2_mm=60.0)
    r = _detail(as_req_mm2=7300.0, section=section)
    s = _steps(r)
    assert r.tension_bars == BarArrangement(6, 40.0)
    assert _limit(s["as_max"]) == pytest.approx(7200.0, rel=REL)
    assert _status(s["as_max"]) == "fail"
    assert r.status == "fail"


def test_gross_area_of_flanged_section() -> None:
    # Ac = 300 × 600 + (1200 - 300) × 150 = 315000; 4 % = 12600.
    assert _limit(_steps(_detail(section=_flanged(1200.0)))["as_max"]) == pytest.approx(12600.0)


def test_no_arrangement_fits() -> None:
    r = _detail(as_req_mm2=8000.0)
    s = _steps(r)
    assert r.tension_bars is None and r.as_prov_mm2 == 0.0
    assert _status(s["as_prov"]) == "fail"
    assert "none fits" in s["as_prov"].substituted
    assert not any(k in s for k in ("bars", "spacing_min", "spacing_max", "as_max", "cover_bar"))
    assert r.status == "fail"


def test_maximum_spacing_is_checked_on_a_wide_beam() -> None:
    # b 600, As,req 500: smallest 7Y10 (549.8); 5Y12 (565.5 ≤ 659.7) has fewer bars → 5Y12,
    # gap (520 - 60)/4 = 115 ≤ 155.
    section = BeamSection(b_mm=600.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    r = _detail(as_req_mm2=500.0, section=section, inputs=Y10_INPUTS)
    s = _steps(r)
    assert r.tension_bars == BarArrangement(5, 12.0)
    assert _num(s["spacing_max"]) == pytest.approx(115.0, rel=REL)
    assert _status(s["spacing_max"]) == "pass"


def test_minimum_spacing_uses_bar_size_when_larger() -> None:
    # 3Y40 chosen for As 3500 in b 300: min clear max(25, 40) = 40; gap (220 - 120)/2 = 50.
    r = _detail(as_req_mm2=3500.0)
    s = _steps(r)
    assert r.tension_bars == BarArrangement(3, 40.0)
    assert _limit(s["spacing_min"]) == 40.0


# --- Cover (Table 3.3) ------------------------------------------------------------


def _with(cover_mm: float, exposure: Exposure, link_mm: float = 10.0) -> DetailingInputs:
    return DetailingInputs(cover_mm, link_mm, 20.0, exposure)


def test_grade_not_permitted_for_exposure() -> None:
    # Original edition. Moderate exposure starts at C35; fcu 30 fails, no cover step.
    r = _detail(inputs=_with(35.0, "moderate"), code=ORIGINAL)
    s = _steps(r)
    assert _status(s["grade_exposure"]) == "fail"
    assert _limit(s["grade_exposure"]) == 35.0
    assert "grade not permitted for moderate exposure" in s["grade_exposure"].substituted
    assert "cover_durability" not in s
    assert r.status == "fail"


def test_c25_below_lowest_mild_column_fails() -> None:
    # Founder Excel default: fcu 25, mild, cover 25. Table 3.3 starts at C30 (VERIFY).
    r = _detail(materials=BeamMaterials(25.0, 460.0), inputs=_with(25.0, "mild"), code=ORIGINAL)
    s = _steps(r)
    assert _status(s["grade_exposure"]) == "fail"
    assert "fcu = 25 < C30" in s["grade_exposure"].substituted


def test_amd3_refers_durability_to_bs8500() -> None:
    # Amd 3: Table 3.3 not applied; info step only, even for a grade Table 3.3 rejects.
    r = _detail(materials=BeamMaterials(25.0, 460.0), inputs=_with(25.0, "moderate"))
    s = _steps(r)
    assert "grade_exposure" not in s and "cover_durability" not in s
    info = s["durability"]
    assert info.check is None
    assert "BS 8500" in info.formula and "not automated" in info.formula
    assert info.clause.startswith("BS 8110-1:1997 + Amd 3 (2007)")
    assert "cover_bar" in s
    assert r.status == "pass"


def test_original_edition_has_no_bs8500_step() -> None:
    assert "durability" not in _steps(_detail(code=ORIGINAL))


@pytest.mark.parametrize(
    ("fcu", "exposure", "cover_min"),
    [
        (30.0, "mild", 25.0),
        (37.0, "moderate", 35.0),  # between columns → C35
        (40.0, "moderate", 30.0),
        (45.0, "severe", 30.0),
        (40.0, "very_severe", 50.0),
        (50.0, "most_severe", 50.0),
        (60.0, "mild", 20.0),  # above C50 → C50
    ],
)
def test_durability_cover_lookup(fcu: float, exposure: Exposure, cover_min: float) -> None:
    r = _detail(materials=BeamMaterials(fcu, 460.0), inputs=_with(60.0, exposure), code=ORIGINAL)
    s = _steps(r)
    assert _limit(s["cover_durability"]) == cover_min
    assert _status(s["cover_durability"]) == "pass"


def test_cover_below_table_value_fails() -> None:
    r = _detail(materials=BeamMaterials(40.0, 460.0), inputs=_with(25.0, "moderate"), code=ORIGINAL)
    assert _status(_steps(r)["cover_durability"]) == "fail"


def test_cover_less_than_bar_size_fails() -> None:
    # b 400, cover 20, Y8 links: 344 inside. Engineer's 3Y32 (2412.7) for As 2400 (automatic
    # selection keeps φ ≤ c + φlink, see below). Cover to main bars 20 + 8 = 28 < 32 → fail.
    # C40 mild: Table 3.3 20 ✓.
    section = BeamSection(b_mm=400.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    r = _detail(
        as_req_mm2=2400.0,
        section=section,
        materials=BeamMaterials(40.0, 460.0),
        inputs=_with(20.0, "mild", link_mm=8.0),
        code=ORIGINAL,
        tension_bars=BarArrangement(3, 32.0),
    )
    s = _steps(r)
    assert r.tension_bars == BarArrangement(3, 32.0)
    assert _num(s["cover_bar"]) == 28.0
    assert _status(s["cover_bar"]) == "fail"
    assert _status(s["cover_durability"]) == "pass"


def test_cover_is_never_changed() -> None:
    r = _detail(inputs=_with(22.0, "mild"), code=ORIGINAL)
    assert _num(_steps(r)["cover_durability"]) == 22.0


# --- Trace structure --------------------------------------------------------------


@pytest.mark.parametrize("as2_req", [0.0, 300.0])
@pytest.mark.parametrize("code", [AMD3, ORIGINAL])
def test_every_step_has_clause_group_and_unique_id(as2_req: float, code: BS8110) -> None:
    r = _detail(as2_req_mm2=as2_req, code=code)
    ids = [s.id for s in r.steps]
    assert len(ids) == len(set(ids))
    for s in r.steps:
        assert s.group == "detailing"
        assert s.id.startswith("beam.B1.detailing.span1.")
        assert s.clause.startswith(code.clause(""))
        assert s.formula


def test_clause_carries_the_original_edition() -> None:
    assert _steps(_detail(code=ORIGINAL))["as_min"].clause == "BS 8110-1:1997 Table 3.25"


def test_steps_round_trip_through_schema() -> None:
    result = DesignResult.from_steps(_detail(as2_req_mm2=300.0).steps)
    model = DesignResultModel.from_domain(result)
    assert DesignResultModel.model_validate_json(model.model_dump_json()).to_domain() == result


# --- Input validation -------------------------------------------------------------


def test_fy_500_is_rejected_until_confirmed() -> None:
    with pytest.raises(DesignInputError, match="fy 250, 410 or 460"):
        _detail(materials=BeamMaterials(30.0, 500.0))


@pytest.mark.parametrize("value", [-1.0, math.nan, math.inf])
def test_invalid_steel_areas_are_rejected(value: float) -> None:
    with pytest.raises(DesignInputError):
        _detail(as_req_mm2=value)
    with pytest.raises(DesignInputError):
        _detail(as2_req_mm2=value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cover_mm": 0.0},
        {"link_diameter_mm": -8.0},
        {"aggregate_mm": math.nan},
        {"exposure": "abrasive"},
    ],
)
def test_invalid_detailing_inputs_are_rejected(kwargs: dict[str, object]) -> None:
    args: dict[str, object] = {
        "cover_mm": 30.0,
        "link_diameter_mm": 10.0,
        "aggregate_mm": 20.0,
        "exposure": "mild",
    } | kwargs
    with pytest.raises(DesignInputError):
        DetailingInputs(**args)  # type: ignore[arg-type]


def test_bars_must_fit_inside_links() -> None:
    with pytest.raises(DesignInputError):
        _detail(section=BeamSection(80.0, 600.0, 540.0, 50.0))


def test_invalid_face_location_and_id_are_rejected() -> None:
    with pytest.raises(DesignInputError):
        _detail(face="top")  # type: ignore[arg-type]
    for element_id, location in ((" ", "span1"), ("B1", "span 1")):
        with pytest.raises(DesignInputError):
            check_detailing(
                element_id=element_id,
                location=location,
                face="sagging",
                section=SECTION,
                materials=C30,
                inputs=INPUTS,
                as_req_mm2=936.0,
                as2_req_mm2=0.0,
                code=AMD3,
            )


def test_invalid_flange_kind_is_rejected() -> None:
    with pytest.raises(DesignInputError):
        _flanged(1200.0, kind="I")


def test_engineer_arrangement_replaces_selection_and_is_checked() -> None:
    # Unit 2.6: suggestions verify a given arrangement. 4Y20 = 1256.6 ≥ 936; 2Y20 = 628 fails.
    chosen = check_detailing(
        element_id="B1",
        location="span1",
        face="sagging",
        section=SECTION,
        materials=C30,
        inputs=INPUTS,
        as_req_mm2=936.0,
        as2_req_mm2=0.0,
        code=AMD3,
        tension_bars=BarArrangement(4, 20.0),
    )
    s = _steps(chosen)
    assert chosen.tension_bars == BarArrangement(4, 20.0)
    assert s["bars"].value == "4Y20" and "engineer" in s["bars"].formula
    assert s["as_prov"].check is not None and s["as_prov"].check.status == "pass"
    small = check_detailing(
        element_id="B1",
        location="span1",
        face="sagging",
        section=SECTION,
        materials=C30,
        inputs=INPUTS,
        as_req_mm2=936.0,
        as2_req_mm2=0.0,
        code=AMD3,
        tension_bars=BarArrangement(2, 20.0),
    )
    assert small.status == "fail"
    assert _steps(small)["as_prov"].check.status == "fail"  # type: ignore[union-attr]


# --- Smallest main bar (founder setting, default Y12, 2026-11-14) ------------------


def test_beam_default_never_selects_bars_below_y12() -> None:
    # Same As,req 234 as test_minimum_steel_governs: with Y10 allowed 3Y10 (235.6); with the
    # default Y12 minimum 3Y12 (339.3, gap (220 - 36)/2 = 92).
    assert INPUTS.min_main_bar_mm == 12.0
    r = _detail(as_req_mm2=100.0)
    assert r.tension_bars == BarArrangement(3, 12.0)
    assert "≥ 12 mm" in _steps(r)["bars"].formula


def test_compression_bars_respect_the_minimum_too() -> None:
    # As' 360 (0.2 % min): Y10 not allowed → 4Y12 (452.4) beats 3Y16 (603.2).
    r = _detail(as2_req_mm2=300.0)
    assert r.compression_bars == BarArrangement(4, 12.0)


def test_minimum_bar_setting_can_be_raised() -> None:
    r = _detail(as_req_mm2=100.0, inputs=replace(INPUTS, min_main_bar_mm=16.0))
    assert r.tension_bars is not None and r.tension_bars.diameter_mm == 16.0


def test_no_fit_message_names_the_allowed_sizes() -> None:
    narrow = BeamSection(b_mm=100.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    r = _detail(as_req_mm2=3000.0, section=narrow)
    assert "Y12-Y40" in _steps(r)["as_prov"].formula


def test_engineer_bars_below_the_minimum_are_still_checked_not_replaced() -> None:
    r = _detail(as_req_mm2=100.0, tension_bars=BarArrangement(4, 10.0))
    assert r.tension_bars == BarArrangement(4, 10.0)


@pytest.mark.parametrize("mark", ["Y", "H", "T"])
def test_bar_mark_setting_labels_high_yield_bars(mark: BarMark) -> None:
    # Founder setting (2026-11-15), shared with EC2: default "Y"; mild steel stays "R".
    inputs = replace(INPUTS, bar_mark=mark)
    assert _steps(_detail(inputs=inputs))["bars"].value == f"3{mark}20"
    mild = _detail(as_req_mm2=100.0, materials=BeamMaterials(30.0, 250.0), inputs=inputs)
    assert _steps(mild)["bars"].value == "4R12"  # as test_mild_steel_columns


def test_unknown_bar_mark_raises() -> None:
    with pytest.raises(DesignInputError):
        replace(INPUTS, bar_mark="B")  # type: ignore[arg-type]


def test_bar_selection_keeps_bars_within_the_cover() -> None:
    # Same beam, automatic selection (founder, 2026-11-15): φ ≤ c + φlink = 28, so no Y32.
    # 5Y25 = 2454.4 (clear (344 - 125)/4 = 54.8) beats 8Y20 = 2513.3; cover check passes.
    section = BeamSection(b_mm=400.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    r = _detail(
        as_req_mm2=2400.0,
        section=section,
        materials=BeamMaterials(40.0, 460.0),
        inputs=_with(20.0, "mild", link_mm=8.0),
        code=ORIGINAL,
    )
    s = _steps(r)
    assert r.tension_bars == BarArrangement(5, 25.0)
    assert _status(s["cover_bar"]) == "pass"
    assert "≤ c + φlink = 28 mm (cover)" in s["bars"].formula


def test_cover_30_with_10_mm_links_allows_every_stock_size() -> None:
    # 30 + 10 = 40 ≥ Y40: the reference beams are unaffected and the rule text unchanged.
    r = _detail(as_req_mm2=3000.0)
    assert "(cover)" not in _steps(r)["bars"].formula


# --- two layers and mixed sizes (spec 18 step 4) ---------------------------------------


def test_two_layers_check_the_gap_and_each_layer() -> None:
    # b 300, c 30, link 10: inside 220. 3Y25 / 2Y16 (engineer's): As,prov 1472.6 + 402.1;
    # layer 2 clear (220 - 32) / 1 = 188; gap 25 ≥ 2 × 20 / 3 = 13.3.
    bars = BarArrangement(3, 25.0, layer2=BarArrangement(2, 16.0))
    st = _steps(_detail(as_req_mm2=1800.0, tension_bars=bars))
    assert st["bars"].value == "3Y25 / 2Y16 (2 layers)"
    assert _num(st["as_prov"]) == pytest.approx(3 * math.pi * 625 / 4 + 2 * math.pi * 256 / 4)
    assert st["as_prov"].substituted == "3 × π × 25² / 4 + 2 × π × 16² / 4"
    assert _num(st["spacing_min_layer2"]) == pytest.approx(188.0)
    assert _num(st["layer_gap"]) == 25.0
    assert _limit(st["layer_gap"]) == pytest.approx(40 / 3)
    assert _status(st["layer_gap"]) == "pass"
    # a gap below 2 hagg / 3 (aggregate 40 → 26.7) fails the check
    deep = _steps(
        _detail(as_req_mm2=1800.0, tension_bars=bars, inputs=replace(INPUTS, aggregate_mm=40.0))
    )
    assert _status(deep["layer_gap"]) == "fail"


def test_mixed_layer_spacing_uses_the_sum_of_bar_sizes() -> None:
    # 3Y20 + 2Y16: clear (220 - 60 - 32) / 4 = 32 ≥ max(25, 20)
    st = _steps(_detail(tension_bars=BarArrangement(3, 20.0, 2, 16.0)))
    assert st["spacing_min"].substituted == "(300 - 2 × 30 - 2 × 10 - 92) / (5 - 1), min 25"
    assert _num(st["spacing_min"]) == pytest.approx(32.0)


def test_mixed_layers_never_hold_bars_the_spacing_rules_would_ignore() -> None:
    """Cl. 3.12.11.2.2 ignores bars smaller than 0.45 × the largest bar in the spacing rules
    (docs/verification/bs8110-tables.md). The practice rule (at most two sizes down) keeps
    every bar a mixed layer may hold at ≥ 0.6 × its corner bars, so counting every bar in
    the clear spacing is right; this guards that the rule is not widened unnoticed."""
    from engine.detailing.bars import BAR_DIAMETERS_MM, _mixable

    pairs = [(a, b) for a in BAR_DIAMETERS_MM for b in BAR_DIAMETERS_MM if _mixable(a, b)]
    assert pairs and min(small / large for large, small in pairs) >= 0.45


@pytest.mark.parametrize(
    ("fy", "face", "kind", "bf", "pct"),
    [
        # Table 3.25 (docs/verification/bs8110-tables.md), b 300, h 600, × bw h = 180 000:
        (460.0, "hogging", "T", 1200.0, 0.26),  # flange in tension, T: 468.0
        (460.0, "hogging", "L", 1200.0, 0.20),  # flange in tension, L: 360.0
        (250.0, "hogging", "T", 1200.0, 0.48),  # 864.0
        (250.0, "hogging", "L", 1200.0, 0.36),  # 648.0
        (460.0, "sagging", "T", 1200.0, 0.18),  # web in tension, bw/b 0.25 < 0.4: 324.0
        (460.0, "sagging", "T", 600.0, 0.13),  # bw/b 0.5 ≥ 0.4: 234.0
        (250.0, "sagging", "T", 1200.0, 0.32),  # 576.0
        (250.0, "sagging", "L", 600.0, 0.24),  # 432.0
    ],
)
def test_table_3_25_minimum_steel_hand_checks(
    fy: float, face: str, kind: str, bf: float, pct: float
) -> None:
    r = _detail(
        as_req_mm2=100.0,
        face=face,  # type: ignore[arg-type]
        section=_flanged(bf, kind),
        materials=BeamMaterials(30.0, fy),
    )
    assert _num(_steps(r)["as_min"]) == pytest.approx(pct / 100 * 300 * 600, rel=REL)
