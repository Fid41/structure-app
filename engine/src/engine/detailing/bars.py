"""Bar sizes and single-layer bar selection (spec 04 §2, unit 2.5b).

Code-independent: the spacing limits come from the caller (each design code). One layer,
one bar size per face (founder, 2026-11-12).

Selection rule (founder, 2026-11-12): at least 2 bars; where the web width is 250 mm or
more, prefer at least 3 bars and fall back to 2 only if no 3-bar option is valid. Among
valid options (the fewest bars of each size giving As,req) take the fewest bars whose
As,prov ≤ `PRACTICAL_AREA_RATIO` × the smallest valid As,prov; a tie goes to the smaller
area (founder, Milestone A review 2026-11-15: 4Y16 rather than 6Y12). Sizes below
`min_diameter_mm` are never chosen (beams: 12 mm by default, founder 2026-11-14), nor sizes
above `max_diameter_mm` (each code's bond-cover limit, founder 2026-11-15).
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

from engine.design.errors import DesignInputError

# Spec 04 §2: Y10-Y40 (BS 4449 preferred sizes).
BAR_DIAMETERS_MM = (10.0, 12.0, 16.0, 20.0, 25.0, 32.0, 40.0)
MIN_BARS = 2
PREFERRED_BARS_WIDE_WEB = 3
# Founder practice rule (2026-11-12), not a code clause.
WIDE_WEB_MIN_WIDTH_MM = 250.0
# Founder practice rule (2026-11-15), not a code clause: fewer, larger bars are preferred
# while their area stays within this ratio of the smallest valid area.
PRACTICAL_AREA_RATIO = 1.2
# The rule as printed in the bars step of both codes.
SELECTION_RULE_TEXT = (
    f"fewest bars with area ≤ {PRACTICAL_AREA_RATIO:g} × the smallest area ≥ As,req that fits"
)
# Founder practice rules (2026-11-14), not code clauses: beam main bars are never smaller
# than Y12 unless the setting says otherwise; links are provided at 25 mm spacing steps.
DEFAULT_MIN_MAIN_BAR_MM = 12.0
LINK_SPACING_STEP_MM = 25.0
# High-yield bar mark in labels such as "3Y20" (founder setting, 2026-11-15, both codes):
# "Y" (default), "H" or "T". Mild steel stays "R".
BarMark = Literal["Y", "H", "T"]
BAR_MARKS: tuple[str, ...] = get_args(BarMark)
DEFAULT_BAR_MARK: BarMark = "Y"


def require_bar_mark(mark: str) -> None:
    if mark not in BAR_MARKS:
        raise DesignInputError(f"bar_mark must be one of {', '.join(BAR_MARKS)}, got {mark!r}")


def bar_area_mm2(diameter_mm: float) -> float:
    return math.pi * diameter_mm**2 / 4


@dataclass(frozen=True)
class SpacingLimits:
    """Clear distance between adjacent bars. `max_clear_mm` None means no upper limit."""

    min_clear_mm: float
    max_clear_mm: float | None


@dataclass(frozen=True)
class BarArrangement:
    count: int
    diameter_mm: float

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int):
            raise DesignInputError(f"bar count must be an integer, got {self.count!r}")
        if self.count < MIN_BARS:
            raise DesignInputError(f"bar count must be ≥ {MIN_BARS}, got {self.count}")
        if not math.isfinite(self.diameter_mm) or self.diameter_mm <= 0:
            raise DesignInputError(f"diameter_mm must be positive, got {self.diameter_mm!r}")

    @property
    def area_mm2(self) -> float:
        return self.count * bar_area_mm2(self.diameter_mm)

    def clear_spacing_mm(self, available_width_mm: float) -> float:
        """Clear gap between bars spread evenly across `available_width_mm` (the width
        inside the links, from outer bar face to outer bar face)."""
        return (available_width_mm - self.count * self.diameter_mm) / (self.count - 1)

    def label(self, prefix: str) -> str:
        return f"{self.count}{prefix}{self.diameter_mm:g}"


def select_bars(
    *,
    as_req_mm2: float,
    available_width_mm: float,
    web_width_mm: float,
    limits: Callable[[float], SpacingLimits],
    min_diameter_mm: float = 0.0,
    max_diameter_mm: float = math.inf,
) -> BarArrangement | None:
    """Practical single-layer arrangement with area ≥ `as_req_mm2` using sizes from
    `min_diameter_mm` to `max_diameter_mm` (rule in the module docstring), or None when no
    size and count fits (the caller reports that as a failing check)."""
    for name, value in (
        ("as_req_mm2", as_req_mm2),
        ("available_width_mm", available_width_mm),
        ("web_width_mm", web_width_mm),
    ):
        if not math.isfinite(value) or value <= 0:
            raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")
    counts: tuple[int, ...] = (PREFERRED_BARS_WIDE_WEB, MIN_BARS)
    if web_width_mm < WIDE_WEB_MIN_WIDTH_MM:
        counts = (MIN_BARS,)
    for min_count in counts:
        best = _best(
            as_req_mm2, available_width_mm, limits, min_count, min_diameter_mm, max_diameter_mm
        )
        if best is not None:
            return best
    return None


def _best(
    as_req_mm2: float,
    available_width_mm: float,
    limits: Callable[[float], SpacingLimits],
    min_count: int,
    min_diameter_mm: float,
    max_diameter_mm: float,
) -> BarArrangement | None:
    options = [
        option
        for diameter in BAR_DIAMETERS_MM
        if min_diameter_mm <= diameter <= max_diameter_mm
        and (
            option := _fewest_for_size(as_req_mm2, available_width_mm, limits, min_count, diameter)
        )
        is not None
    ]
    if not options:
        return None
    smallest_mm2 = min(o.area_mm2 for o in options)
    practical = [o for o in options if o.area_mm2 <= PRACTICAL_AREA_RATIO * smallest_mm2 + 1e-9]
    return min(practical, key=lambda o: (o.count, o.area_mm2))


def _fewest_for_size(
    as_req_mm2: float,
    available_width_mm: float,
    limits: Callable[[float], SpacingLimits],
    min_count: int,
    diameter_mm: float,
) -> BarArrangement | None:
    """Fewest bars of one size giving the area, within both spacing limits."""
    lim = limits(diameter_mm)
    count = max(min_count, math.ceil(as_req_mm2 / bar_area_mm2(diameter_mm) - 1e-9))
    while True:
        option = BarArrangement(count, diameter_mm)
        clear = option.clear_spacing_mm(available_width_mm)
        if clear < lim.min_clear_mm:
            return None  # more bars only close the gap further
        if lim.max_clear_mm is None or clear <= lim.max_clear_mm:
            return option
        count += 1
