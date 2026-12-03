"""Single-layer bar selection (unit 2.5b). Hand calculations beside each test.

Founder rule (2026-11-12): ≥ 2 bars; web ≥ 250 mm prefers ≥ 3 bars; smallest
As,prov ≥ As,req among valid options.
"""

import math
from collections.abc import Callable
from typing import Any

import pytest

from engine.design import DesignInputError
from engine.detailing.bars import (
    BarArrangement,
    SpacingLimits,
    bar_area_mm2,
    layered_arrangements,
    parse_bars,
    select_bars,
)


def _limits(
    min_clear_mm: float = 25.0, max_clear_mm: float | None = 160.0
) -> Callable[[float], SpacingLimits]:
    def limits(diameter_mm: float) -> SpacingLimits:
        return SpacingLimits(max(min_clear_mm, diameter_mm), max_clear_mm)

    return limits


def test_bar_area() -> None:
    assert bar_area_mm2(20.0) == pytest.approx(314.15926536, rel=1e-9)


def test_arrangement_area_spacing_and_label() -> None:
    bars = BarArrangement(3, 20.0)
    assert bars.area_mm2 == pytest.approx(942.477796, rel=1e-9)
    # (300 - 2 × 30 - 2 × 10 - 3 × 20) / 2 = 80
    assert bars.clear_spacing_mm(220.0) == 80.0
    assert bars.label("Y") == "3Y20"


def test_founder_hand_check_selects_3y20() -> None:
    # b 300, cover 30, Y10 links → 220 mm inside. As,req 936:
    # 5Y16 1005 (35 mm), 3Y20 942 (80 mm), 3Y25 1473; Y10/Y12 too tight → 3Y20.
    bars = select_bars(
        as_req_mm2=936.0, available_width_mm=220.0, web_width_mm=300.0, limits=_limits()
    )
    assert bars == BarArrangement(3, 20.0)


def test_wide_web_prefers_three_bars() -> None:
    # As,req 400, no maximum: with ≥ 3 bars → 4Y12 (452) beats 6Y10 (471), 3Y16 (603).
    # A 2-bar option 2Y16 (402) is smaller but not preferred on a 300 mm web.
    bars = select_bars(
        as_req_mm2=400.0, available_width_mm=200.0, web_width_mm=300.0, limits=_limits(25.0, None)
    )
    assert bars == BarArrangement(4, 12.0)


def test_narrow_web_allows_two_bars() -> None:
    bars = select_bars(
        as_req_mm2=400.0, available_width_mm=200.0, web_width_mm=200.0, limits=_limits(25.0, None)
    )
    assert bars == BarArrangement(2, 16.0)


def test_wide_web_falls_back_to_two_bars_when_three_do_not_fit() -> None:
    # 90 mm inside, As,req 500: every ≥ 3-bar option is tighter than its minimum
    # (3Y16 21 mm, 3Y20 15 mm, 5Y12 7.5 mm). 2 bars: 2Y20 628 (50 mm ≥ 25) is smallest
    # (2Y16 402 too small, 2Y25 982 larger).
    bars = select_bars(
        as_req_mm2=500.0, available_width_mm=90.0, web_width_mm=250.0, limits=_limits(25.0, None)
    )
    assert bars == BarArrangement(2, 20.0)


def test_maximum_spacing_adds_bars() -> None:
    # 520 mm inside, As,req 300, max 160: 3Y12 gap 242 > 160 → 4Y12 452 (157 mm);
    # Y10 needs 4 bars: 314 at (520 - 40)/3 = 160 ≤ 160 → 4Y10 is smallest.
    bars = select_bars(
        as_req_mm2=300.0, available_width_mm=520.0, web_width_mm=600.0, limits=_limits()
    )
    assert bars == BarArrangement(4, 10.0)


def test_nothing_fits_returns_none() -> None:
    # 220 mm inside, As,req 8000: 3Y40 3770 too small, 4Y40 gap 20 < 40.
    assert (
        select_bars(
            as_req_mm2=8000.0, available_width_mm=220.0, web_width_mm=300.0, limits=_limits()
        )
        is None
    )


def test_selected_area_is_never_less_than_required() -> None:
    for as_req in (50.0, 236.0, 600.0, 936.0, 1500.0, 2500.0):
        bars = select_bars(
            as_req_mm2=as_req, available_width_mm=220.0, web_width_mm=300.0, limits=_limits()
        )
        assert bars is not None and bars.area_mm2 >= as_req


@pytest.mark.parametrize(
    "kwargs",
    [
        {"as_req_mm2": 0.0},
        {"as_req_mm2": math.nan},
        {"available_width_mm": -1.0},
        {"web_width_mm": math.inf},
    ],
)
def test_invalid_inputs_are_rejected(kwargs: dict[str, float]) -> None:
    args: dict[str, Any] = {
        "as_req_mm2": 900.0,
        "available_width_mm": 220.0,
        "web_width_mm": 300.0,
    } | kwargs
    with pytest.raises(DesignInputError):
        select_bars(limits=_limits(), **args)


@pytest.mark.parametrize(("count", "diameter"), [(1, 20.0), (2, 0.0), (2, math.nan)])
def test_invalid_arrangement_is_rejected(count: int, diameter: float) -> None:
    with pytest.raises(DesignInputError):
        BarArrangement(count, diameter)


def test_non_integer_count_is_rejected() -> None:
    with pytest.raises(DesignInputError):
        BarArrangement(True, 20.0)


def test_max_diameter_excludes_larger_sizes() -> None:
    # As 2400 in 344 mm: without a limit 3Y32 (2412.7); with φ ≤ 28 → 5Y25 (2454.4)
    def limits(diameter_mm: float) -> SpacingLimits:
        return SpacingLimits(max(25.0, diameter_mm), None)

    free = select_bars(
        as_req_mm2=2400.0, available_width_mm=344.0, web_width_mm=400.0, limits=limits
    )
    capped = select_bars(
        as_req_mm2=2400.0,
        available_width_mm=344.0,
        web_width_mm=400.0,
        limits=limits,
        max_diameter_mm=28.0,
    )
    assert free == BarArrangement(3, 32.0)
    assert capped == BarArrangement(5, 25.0)


def test_max_diameter_below_min_gives_none() -> None:
    def limits(diameter_mm: float) -> SpacingLimits:
        return SpacingLimits(25.0, None)

    assert (
        select_bars(
            as_req_mm2=500.0,
            available_width_mm=300.0,
            web_width_mm=300.0,
            limits=limits,
            min_diameter_mm=12.0,
            max_diameter_mm=10.0,
        )
        is None
    )


# --- practicality rule (founder, Milestone A review 2026-11-15) -------------------------


def test_fewer_bars_within_1_2_of_the_smallest_area() -> None:
    # As,req 650, 220 mm inside, 300 mm web (≥ 3 bars), min clear max(25, φ):
    # 9Y10 706.9 gap 16.3 < 25 ✗; 6Y12 678.6 gap 29.6 ✓ (smallest); 4Y16 804.2 gap 52 ✓;
    # 3Y20 942.5. Limit 1.2 × 678.6 = 814.3: 4Y16 qualifies with fewer bars, 3Y20 does not.
    bars = select_bars(
        as_req_mm2=650.0, available_width_mm=220.0, web_width_mm=300.0, limits=_limits(25.0, None)
    )
    assert bars == BarArrangement(4, 16.0)


def test_fewer_bars_above_1_2_are_not_taken() -> None:
    # As,req 1100, 220 mm inside, ≥ 3 bars, no max: 6Y16 1206.4 gap 24.8 < 25 ✗;
    # 4Y20 1256.6 gap 46.7 ✓ (smallest); 3Y25 1472.6 ≤ 1.2 × 1256.6 = 1508.0 → 3Y25.
    # As,req 1300: 5Y20 1570.8 gap 30 ✓, 3Y25 1472.6 (smallest), 2 bars not allowed, 3Y32
    # 2412.7 > 1767.1 → 3Y25.
    wide = _limits(25.0, None)
    assert select_bars(
        as_req_mm2=1100.0, available_width_mm=220.0, web_width_mm=300.0, limits=wide
    ) == BarArrangement(3, 25.0)
    assert select_bars(
        as_req_mm2=1300.0, available_width_mm=220.0, web_width_mm=300.0, limits=wide
    ) == BarArrangement(3, 25.0)


# --- two layers and mixed sizes (spec 18 step 4) ---------------------------------------


def test_centroid_of_two_layers_founder_example() -> None:
    # 3Y25 / 2Y12, c 30, link 10, gap 25: y1 = 40 + 12.5 = 52.5, y2 = 40 + 25 + 25 + 6 = 96;
    # ȳ = (1472.6 × 52.5 + 226.2 × 96) / 1698.8 = 58.29 mm, d = 450 - 58.29 = 391.7 mm.
    bars = BarArrangement(3, 25.0, layer2=BarArrangement(2, 12.0))
    a1, a2 = 3 * bar_area_mm2(25.0), 2 * bar_area_mm2(12.0)
    assert bars.area_mm2 == pytest.approx(a1 + a2)
    assert bars.centroid_mm(40.0, 25.0) == pytest.approx((a1 * 52.5 + a2 * 96.0) / (a1 + a2))
    assert bars.centroid_mm(40.0, 25.0) == pytest.approx(58.29, abs=0.01)
    assert 450.0 - bars.centroid_mm(40.0, 25.0) == pytest.approx(391.7, abs=0.01)


def test_mixed_layer_sits_on_the_links() -> None:
    # 2Y25 + 1Y20: each bar on the links; ȳ = 40 + (981.7 × 12.5 + 314.2 × 10) / 1295.9
    bars = BarArrangement(2, 25.0, 1, 20.0)
    expected = 40 + (2 * bar_area_mm2(25) * 12.5 + bar_area_mm2(20) * 10) / bars.area_mm2
    assert bars.centroid_mm(40.0, 25.0) == pytest.approx(expected)
    assert bars.bars == 3 and bars.largest_mm == 25.0
    assert bars.clear_spacing_mm(150.0) == pytest.approx((150 - 50 - 20) / 2)


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("3Y20", "3Y20"),
        ("2Y25 + 1Y20", "2Y25 + 1Y20"),
        ("2Y25+1Y20", "2Y25 + 1Y20"),
        ("3Y25 / 2Y16 (2 layers)", "3Y25 / 2Y16 (2 layers)"),
        ("3Y25/2Y16", "3Y25 / 2Y16 (2 layers)"),
        ("2Y25+1Y20/2Y16(2 layers)", "2Y25 + 1Y20 / 2Y16 (2 layers)"),
    ],
)
def test_labels_parse_back(text: str, label: str) -> None:
    assert parse_bars(text, "Y").label("Y") == label


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("3Y14", "bar size 14"),
        ("3H20", "use Y"),
        ("3Y20 / 4Y16", "no more bars than the first"),
        ("2Y25 + 1Y12", "at most 2 sizes down"),
        ("2Y20 + 1Y25", "smaller"),
        ("Y20", "not a bars label"),
        ("1Y20", "≥ 2"),
    ],
)
def test_bad_labels_are_refused(text: str, message: str) -> None:
    with pytest.raises(DesignInputError, match=message):
        parse_bars(text, "Y")


def _pick(
    as_req: float,
    min_clear_mm: float = 25.0,
    *,
    mixed: bool = True,
    second_layer: Callable[[float], bool] | None = lambda _: True,
) -> str | None:
    bars = select_bars(
        as_req_mm2=as_req,
        available_width_mm=150.0,
        web_width_mm=230.0,
        limits=_limits(min_clear_mm),
        min_diameter_mm=12.0,
        max_diameter_mm=25.0,
        mixed=mixed,
        second_layer=second_layer,
    )
    return None if bars is None else bars.label("Y")


def test_selection_tries_one_size_then_two_sizes_then_two_layers() -> None:
    assert _pick(1400.0) == "3Y25"  # one layer of one size
    # minimum clear 38: 3Y25 (clear 37.5) does not fit, 2Y25 = 982 and 3Y20 = 942 are short;
    # two sizes: 2Y25 + 1Y16 = 981.7 + 201.1 = 1182.8, clear (150 - 50 - 16) / 2 = 42 ≥ 38
    # (2Y25 + 1Y20 = 1295.9 also fits but has more steel)
    assert _pick(1100.0, 38.0) == "2Y25 + 1Y16"
    # beyond 3Y25 = 1472.6 in 150 mm: two layers, fewest bars 2Y25 / 2Y20 = 1610.1
    assert _pick(1479.0) == "2Y25 / 2Y20 (2 layers)"


def test_no_second_layer_without_the_gap_or_for_compression() -> None:
    assert _pick(1479.0, second_layer=lambda _: False) is None
    assert _pick(1479.0, mixed=False, second_layer=None) is None


def test_layered_arrangements_keep_layer_two_in_line() -> None:
    for bars in layered_arrangements(150.0, [12.0, 16.0, 20.0, 25.0]):
        if bars.layer2 is not None:
            assert bars.layer2.bars <= bars.bars and bars.layer2.diameter_mm <= bars.diameter_mm


def test_second_layer_may_be_a_mixed_pair() -> None:
    # 3Y25 / 2Y20 + 1Y16: layer 2 on the Y25 bars + 25: base 40 + 25 + 25 = 90
    bars = parse_bars("3Y25/2Y20+1Y16", "Y")
    assert bars.label("Y") == "3Y25 / 2Y20 + 1Y16 (2 layers)"
    assert bars.layer2 == BarArrangement(2, 20.0, 1, 16.0)
    a1, a2, a3 = 3 * bar_area_mm2(25), 2 * bar_area_mm2(20), bar_area_mm2(16)
    expected = (a1 * 52.5 + a2 * 100.0 + a3 * 98.0) / (a1 + a2 + a3)
    assert bars.centroid_mm(40.0, 25.0) == pytest.approx(expected)


def test_a_second_layer_that_breaks_the_rules_is_refused_with_its_reason() -> None:
    with pytest.raises(DesignInputError, match="at most 2 sizes down"):
        parse_bars("3Y25/2Y25+1Y12", "Y")
    with pytest.raises(DesignInputError, match="no more bars than the first"):
        parse_bars("2Y25/2Y20+1Y16", "Y")
