"""Slab bars as a size at a spacing ("Y12 @ 200"), per metre width (spec 19).

Code-independent: the spacing limit comes from the caller (each design code).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from engine.detailing.bars import bar_area_mm2
from engine.units import m_to_mm

# Practice choices (founder, spec 19): Y10-Y16 at 100-300 mm in 25 mm steps by default;
# Y20 may be allowed through the slab detailing setting (founder, spec 19 step 3a-3).
SLAB_BAR_DIAMETERS_MM = (10.0, 12.0, 16.0)
SLAB_BAR_OPTIONS_MM = (*SLAB_BAR_DIAMETERS_MM, 20.0)
SLAB_SPACING_STEP_MM = 25.0
SLAB_SPACINGS_MM = tuple(100.0 + SLAB_SPACING_STEP_MM * i for i in range(9))  # 100 … 300


@dataclass(frozen=True)
class BarSpacing:
    diameter_mm: float
    spacing_mm: float

    @property
    def area_mm2_per_m(self) -> float:
        return bar_area_mm2(self.diameter_mm) * m_to_mm(1.0) / self.spacing_mm

    def label(self, prefix: str) -> str:
        return f"{prefix}{self.diameter_mm:g} @ {self.spacing_mm:g}"


def select_bar_spacing(
    as_req_mm2_per_m: float,
    sizes_mm: Sequence[float],
    spacings_mm: Sequence[float],
    max_spacing_mm: Callable[[BarSpacing], float],
) -> BarSpacing | None:
    """For each size the widest spacing giving the area within its limit; then the smallest
    area provided, ties to the wider spacing (founder rule). None when nothing works."""
    options: list[BarSpacing] = []
    for size in sizes_mm:
        fitting = [
            option
            for spacing in spacings_mm
            if (option := BarSpacing(size, spacing)).area_mm2_per_m >= as_req_mm2_per_m
            and spacing <= max_spacing_mm(option)
        ]
        if fitting:
            options.append(max(fitting, key=lambda o: o.spacing_mm))
    if not options:
        return None
    return min(options, key=lambda o: (o.area_mm2_per_m, -o.spacing_mm))
