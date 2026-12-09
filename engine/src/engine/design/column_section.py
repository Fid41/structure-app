"""Rectangular column section with a symmetric bar layout (spec 20 step 1a, unit 5.3).

Bending about x acts across h (depth h, width b); bending about y acts across b (depth b,
width h). Bars: one size, 4, 6, 8 or 12 bars laid out symmetrically (founder practice).
"""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from engine.design.errors import DesignInputError

ColumnAxis = Literal["x", "y"]

# Bars along each face of width b (at ±h/2) and along each face of width h (at ±b/2),
# corner bars counted on both. Founder practice (spec 20, 2026-12-09): 6 bars put the
# extra pair in the b faces, so they resist bending about x.
BARS_PER_FACE = MappingProxyType({4: (2, 2), 6: (3, 2), 8: (3, 3), 12: (4, 4)})


@dataclass(frozen=True)
class ColumnSection:
    b_mm: float
    h_mm: float
    cover_mm: float  # nominal cover to the links
    link_mm: float
    bar_count: int
    bar_mm: float

    def __post_init__(self) -> None:
        if self.bar_count not in BARS_PER_FACE:
            raise DesignInputError(f"column bars: 4, 6, 8 or 12 bars (got {self.bar_count})")
        if min(self.b_mm, self.h_mm, self.bar_mm) <= 0 or min(self.cover_mm, self.link_mm) < 0:
            raise DesignInputError("column b, h and bar size > 0; cover and links ≥ 0")
        if 2 * self.edge_mm >= min(self.b_mm, self.h_mm):
            raise DesignInputError(
                f"cover {self.cover_mm:g} + link {self.link_mm:g} + bar {self.bar_mm:g} mm"
                f" leaves no core in a {self.b_mm:g} × {self.h_mm:g} column"
            )

    @property
    def edge_mm(self) -> float:
        """Face of the section to the centre of a corner bar."""
        return self.cover_mm + self.link_mm + self.bar_mm / 2

    @property
    def gross_area_mm2(self) -> float:
        return self.b_mm * self.h_mm

    @property
    def bar_area_mm2(self) -> float:
        return 3.141592653589793 * self.bar_mm**2 / 4

    @property
    def steel_area_mm2(self) -> float:
        return self.bar_count * self.bar_area_mm2

    @property
    def bars(self) -> tuple[tuple[float, float], ...]:
        """Bar centres (along b, along h) from the section centre, in mm."""
        along_b, along_h = BARS_PER_FACE[self.bar_count]
        xe, ye = self.b_mm / 2 - self.edge_mm, self.h_mm / 2 - self.edge_mm
        on_b_faces = [
            (-xe + 2 * xe * i / (along_b - 1), y) for y in (-ye, ye) for i in range(along_b)
        ]
        between = [
            (x, -ye + 2 * ye * j / (along_h - 1)) for x in (-xe, xe) for j in range(1, along_h - 1)
        ]
        return tuple(on_b_faces + between)

    def depth_mm(self, axis: ColumnAxis) -> float:
        """Section depth in the plane of bending."""
        return self.h_mm if axis == "x" else self.b_mm

    def width_mm(self, axis: ColumnAxis) -> float:
        return self.b_mm if axis == "x" else self.h_mm

    def bar_depths_mm(self, axis: ColumnAxis) -> tuple[float, ...]:
        """Each bar's distance from the compression face (the + face) for bending about
        `axis`."""
        half = self.depth_mm(axis) / 2
        return tuple(half - (y if axis == "x" else x) for x, y in self.bars)
