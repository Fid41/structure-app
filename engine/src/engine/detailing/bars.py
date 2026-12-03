"""Bar sizes and bar selection (spec 04 §2, unit 2.5b; spec 18 step 4).

Code-independent: the spacing limits come from the caller (each design code).

An arrangement is one or two layers (spec 18 step 4, founder 2026-12-03). A layer holds
`count` corner-and-main bars of one size, optionally with `extra_count` bars of a smaller
size between them (at most two sizes down the series; the corner bars are the larger, at
least 2). A second layer sits on the first, its bars vertically in line with bars of the
first (so it has no more bars than the first), at the layer gap. Selection tries one layer
of one size, then one layer of two sizes, then two layers of one size each (the second no
larger than the first).

Selection rule (founder, 2026-11-12): at least 2 bars; where the web width is 250 mm or
more, prefer at least 3 bars and fall back to 2 only if no 3-bar option is valid. Among
valid options (the fewest bars of each size giving As,req) take the fewest bars whose
As,prov ≤ `PRACTICAL_AREA_RATIO` × the smallest valid As,prov; a tie goes to the smaller
area (founder, Milestone A review 2026-11-15: 4Y16 rather than 6Y12). Sizes below
`min_diameter_mm` are never chosen (beams: 12 mm by default, founder 2026-11-14), nor sizes
above `max_diameter_mm` (each code's bond-cover limit, founder 2026-11-15).
"""

import math
import re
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


# Founder practice rule (2026-12-03): the smaller bars of a mixed layer are at most this many
# sizes below the corner bars in `BAR_DIAMETERS_MM`.
MAX_MIXED_SIZE_STEPS = 2
# Founder practice value (2026-12-03, spacer bars): clear gap between two layers, a Beam
# detailing setting; each code checks it against its minimum.
DEFAULT_LAYER_GAP_MM = 25.0


@dataclass(frozen=True)
class BarArrangement:
    """`count` bars of `diameter_mm` (the corner bars of the layer nearest the tension
    face), `extra_count` smaller bars of `extra_mm` between them, and an optional second
    layer (itself one layer)."""

    count: int
    diameter_mm: float
    extra_count: int = 0
    extra_mm: float = 0.0
    layer2: "BarArrangement | None" = None

    def __post_init__(self) -> None:
        for name in ("count", "extra_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise DesignInputError(f"bar count must be an integer, got {value!r}")
        if self.count < MIN_BARS:
            raise DesignInputError(f"bar count must be ≥ {MIN_BARS}, got {self.count}")
        if not math.isfinite(self.diameter_mm) or self.diameter_mm <= 0:
            raise DesignInputError(f"diameter_mm must be positive, got {self.diameter_mm!r}")
        if self.extra_count < 0 or (self.extra_count > 0) != (self.extra_mm > 0):
            raise DesignInputError("extra bars need both a count and a size")
        if self.extra_count and not _mixable(self.diameter_mm, self.extra_mm):
            raise DesignInputError(
                f"bars of {self.extra_mm:g} mm cannot sit between {self.diameter_mm:g} mm bars: "
                f"smaller, at most {MAX_MIXED_SIZE_STEPS} sizes down"
            )
        second = self.layer2
        if second is not None and (second.layer2 is not None or second.bars > self.bars):
            raise DesignInputError(
                "a second layer has no more bars than the first (vertically in line) "
                "and no layer of its own"
            )

    @property
    def bars(self) -> int:
        """Bars in the layer nearest the tension face."""
        return self.count + self.extra_count

    @property
    def is_simple(self) -> bool:
        """One layer of one size."""
        return not self.extra_count and self.layer2 is None

    @property
    def area_mm2(self) -> float:
        own = self.count * bar_area_mm2(self.diameter_mm)
        own += self.extra_count * bar_area_mm2(self.extra_mm)
        return own + (self.layer2.area_mm2 if self.layer2 else 0.0)

    @property
    def largest_mm(self) -> float:
        return max(self.diameter_mm, self.layer2.diameter_mm if self.layer2 else 0.0)

    def clear_spacing_mm(self, available_width_mm: float) -> float:
        """Clear gap between the bars of the layer nearest the face, spread evenly across
        `available_width_mm` (the width inside the links)."""
        widths = self.count * self.diameter_mm + self.extra_count * self.extra_mm
        return (available_width_mm - widths) / (self.bars - 1)

    def centroid_mm(self, to_bars_mm: float, layer_gap_mm: float) -> float:
        """Depth of the steel centroid from the tension face. Every bar of a layer sits on
        the links (centre at `to_bars_mm` + φ/2); the second layer sits on the first's
        larger bars plus the gap."""
        terms = [
            (self.count, self.diameter_mm, to_bars_mm),
            (self.extra_count, self.extra_mm, to_bars_mm),
        ]
        if self.layer2 is not None:
            base = to_bars_mm + self.diameter_mm + layer_gap_mm
            second = self.layer2
            terms += [
                (second.count, second.diameter_mm, base),
                (second.extra_count, second.extra_mm, base),
            ]
        area = sum(n * bar_area_mm2(phi) for n, phi, _ in terms)
        return sum(n * bar_area_mm2(phi) * (at + phi / 2) for n, phi, at in terms) / area

    def label(self, prefix: str) -> str:
        """ "3Y20"; "2Y25 + 1Y20" (one layer, two sizes); "3Y25 / 2Y16 (2 layers)"."""
        own = f"{self.count}{prefix}{self.diameter_mm:g}"
        if self.extra_count:
            own += f" + {self.extra_count}{prefix}{self.extra_mm:g}"
        return own if self.layer2 is None else f"{own} / {self.layer2.label(prefix)} (2 layers)"

    def area_text(self) -> str:
        """Σ n π φ² / 4 as substituted numbers."""
        groups = [(self.count, self.diameter_mm), (self.extra_count, self.extra_mm)]
        if self.layer2 is not None:
            second = self.layer2
            groups += [(second.count, second.diameter_mm), (second.extra_count, second.extra_mm)]
        return " + ".join(f"{n} × π × {phi:g}² / 4" for n, phi in groups if n)


_GROUP = r"(\d+)([A-Z])(\d+)"
_LAYER = rf"{_GROUP}(?:\+{_GROUP})?"
_LABEL = re.compile(rf"^{_LAYER}(?:/{_LAYER}(?:\(2layers\))?)?$")


def parse_bars(text: str, letters: str) -> BarArrangement:
    """A bars label back to an arrangement: "3Y20", "2Y25 + 1Y20", "3Y25 / 2Y16 (2 layers)";
    spaces optional ("3Y25/2Y16"). `letters`: the bar letters allowed (e.g. "Y" or "R")."""
    match = _LABEL.match(re.sub(r"\s+", "", text))
    if match is None:
        raise DesignInputError(
            f"{text!r} is not a bars label like '3Y25', '2Y25 + 1Y20' or '3Y25 / 2Y16'"
        )
    g = match.groups()
    marks = {x for x in g[1::3] if x is not None}
    if not marks <= set(letters):
        raise DesignInputError(f"{text!r}: use {' or '.join(letters)} for the bars")
    sizes = [float(x) for x in g[2::3] if x is not None]
    unknown = [x for x in sizes if x not in BAR_DIAMETERS_MM]
    if unknown:
        raise DesignInputError(
            f"{text!r}: bar size {unknown[0]:g} is not one of "
            + ", ".join(f"{x:g}" for x in BAR_DIAMETERS_MM)
        )

    def layer(at: int) -> tuple[int, float, int, float]:
        n, _, phi, m, _, small = g[at : at + 6]
        return int(n), float(phi), int(m or 0), float(small or 0)

    second = None if g[6] is None else BarArrangement(*layer(6))
    return BarArrangement(*layer(0), layer2=second)


def _mixable(large_mm: float, small_mm: float) -> bool:
    if large_mm not in BAR_DIAMETERS_MM or small_mm not in BAR_DIAMETERS_MM:
        return False
    steps = BAR_DIAMETERS_MM.index(large_mm) - BAR_DIAMETERS_MM.index(small_mm)
    return 1 <= steps <= MAX_MIXED_SIZE_STEPS


def select_bars(
    *,
    as_req_mm2: float,
    available_width_mm: float,
    web_width_mm: float,
    limits: Callable[[float], SpacingLimits],
    min_diameter_mm: float = 0.0,
    max_diameter_mm: float = math.inf,
    mixed: bool = False,
    second_layer: Callable[[float], bool] | None = None,
) -> BarArrangement | None:
    """Practical arrangement with area ≥ `as_req_mm2` using sizes from `min_diameter_mm` to
    `max_diameter_mm` (rule in the module docstring), or None when nothing fits (the caller
    reports that as a failing check). One layer of one size first; with `mixed`, then one
    layer of two sizes; with `second_layer` (whether the layer gap passes the code minimum
    for a largest bar), then two layers."""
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
    sizes = [x for x in BAR_DIAMETERS_MM if min_diameter_mm <= x <= max_diameter_mm]
    layers = [layer for x in sizes for layer in _layers(x, available_width_mm, limits)]

    def no_max(diameter_mm: float) -> SpacingLimits:  # the maximum governs the face layer only
        return SpacingLimits(limits(diameter_mm).min_clear_mm, None)

    tops = [layer for x in sizes for layer in _layers(x, available_width_mm, no_max)]
    tiers: list[list[BarArrangement]] = []
    if mixed:
        mixed_layers = [
            layer
            for x in sizes
            for y in sizes
            if _mixable(x, y)
            for layer in _layers(x, available_width_mm, limits, y)
        ]
        tiers.append([x for x in mixed_layers if x.bars >= counts[-1]])
    if second_layer is not None:
        tiers.append(
            [
                BarArrangement(first.count, first.diameter_mm, layer2=top)
                for first in layers
                if first.bars >= counts[-1] and second_layer(first.diameter_mm)
                for top in tops
                if top.diameter_mm <= first.diameter_mm and top.bars <= first.bars
            ]
        )
    for tier in tiers:
        found = _practical([x for x in tier if x.area_mm2 >= as_req_mm2 - 1e-9])
        if found is not None:
            return found
    return None


def layered_arrangements(width_mm: float, sizes: list[float]) -> list[BarArrangement]:
    """Every one-layer-of-two-sizes and two-layer arrangement of `sizes` whose layers fit
    side by side in `width_mm` (spacing is left to the design check). For bar suggestions."""

    def fits(_: float) -> SpacingLimits:
        return SpacingLimits(0.0, None)

    one = [layer for x in sizes for layer in _layers(x, width_mm, fits)]
    mixed = [
        layer
        for x in sizes
        for y in sizes
        if _mixable(x, y)
        for layer in _layers(x, width_mm, fits, y)
    ]
    two = [
        BarArrangement(first.count, first.diameter_mm, layer2=top)
        for first in one
        for top in one
        if top.diameter_mm <= first.diameter_mm and top.bars <= first.bars
    ]
    return mixed + two


def _layers(
    diameter_mm: float,
    available_width_mm: float,
    limits: Callable[[float], SpacingLimits],
    extra_mm: float = 0.0,
) -> list[BarArrangement]:
    """Every layer of `diameter_mm` corner bars (and `extra_mm` bars between them) whose
    clear spacing is within the limits of its larger bar."""
    lim, out = limits(diameter_mm), []
    for count in range(MIN_BARS, int(available_width_mm // diameter_mm) + 1):
        for extra in range(1, int(available_width_mm // extra_mm) + 1) if extra_mm else (0,):
            layer = BarArrangement(count, diameter_mm, extra, extra_mm if extra else 0.0)
            clear = layer.clear_spacing_mm(available_width_mm)
            if clear >= lim.min_clear_mm and (
                lim.max_clear_mm is None or clear <= lim.max_clear_mm
            ):
                out.append(layer)
    return out


def _practical(options: list[BarArrangement]) -> BarArrangement | None:
    if not options:
        return None
    smallest_mm2 = min(o.area_mm2 for o in options)
    practical = [o for o in options if o.area_mm2 <= PRACTICAL_AREA_RATIO * smallest_mm2 + 1e-9]
    return min(practical, key=lambda o: (o.bars + (o.layer2.bars if o.layer2 else 0), o.area_mm2))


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
