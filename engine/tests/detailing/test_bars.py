"""Single-layer bar selection (unit 2.5b). Hand calculations beside each test.

Founder rule (2026-11-12): ≥ 2 bars; web ≥ 250 mm prefers ≥ 3 bars; smallest
As,prov ≥ As,req among valid options.
"""

import math
from collections.abc import Callable

import pytest

from engine.design import DesignInputError
from engine.detailing.bars import BarArrangement, SpacingLimits, bar_area_mm2, select_bars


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
    args = {"as_req_mm2": 900.0, "available_width_mm": 220.0, "web_width_mm": 300.0} | kwargs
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
