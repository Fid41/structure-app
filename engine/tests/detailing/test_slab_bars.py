"""Slab bars as a size at a spacing (spec 19 step 1). Areas by hand: π φ²/4 × 1000 / s."""

import math

import pytest

from engine.detailing.slab_bars import (
    SLAB_BAR_DIAMETERS_MM,
    SLAB_SPACINGS_MM,
    BarSpacing,
    select_bar_spacing,
)


def _no_limit(_: BarSpacing) -> float:
    return 1000.0


def test_practice_sizes_and_spacings() -> None:
    assert SLAB_BAR_DIAMETERS_MM == (10.0, 12.0, 16.0)
    assert SLAB_SPACINGS_MM == (100.0, 125.0, 150.0, 175.0, 200.0, 225.0, 250.0, 275.0, 300.0)


def test_area_per_metre_and_label() -> None:
    bars = BarSpacing(12.0, 200.0)
    assert bars.area_mm2_per_m == pytest.approx(math.pi * 36 * 1000 / 200)  # 565.5
    assert bars.label("Y") == "Y12 @ 200"
    assert BarSpacing(10.0, 125.0).label("R") == "R10 @ 125"


def test_smallest_area_of_each_size_at_its_widest_spacing() -> None:
    # As 500: Y10 @ 150 = 523.6, Y12 @ 225 = 502.7, Y16 @ 300 = 670.2 → Y12 @ 225
    chosen = select_bar_spacing(500.0, SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, _no_limit)
    assert chosen == BarSpacing(12.0, 225.0)


def test_spacing_limit_is_respected() -> None:
    # limit 200: Y10 @ 150 = 523.6, Y12 @ 200 = 565.5, Y16 @ 200 = 1005.3 → Y10 @ 150
    chosen = select_bar_spacing(500.0, SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, lambda _: 200.0)
    assert chosen == BarSpacing(10.0, 150.0)


def test_limit_sees_each_candidate() -> None:
    seen: list[BarSpacing] = []

    def limit(bars: BarSpacing) -> float:
        seen.append(bars)
        return 300.0 if bars.diameter_mm == 16.0 else 0.0

    chosen = select_bar_spacing(500.0, SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, limit)
    assert chosen == BarSpacing(16.0, 300.0)
    assert {b.diameter_mm for b in seen} == {10.0, 12.0, 16.0}


def test_none_when_nothing_gives_the_area() -> None:
    # Y16 @ 100 = 2010.6 is the most on offer
    assert select_bar_spacing(2100.0, SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, _no_limit) is None


def test_zero_area_takes_the_widest_spacing_of_the_smallest_bar() -> None:
    chosen = select_bar_spacing(0.0, SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, _no_limit)
    assert chosen == BarSpacing(10.0, 300.0)
