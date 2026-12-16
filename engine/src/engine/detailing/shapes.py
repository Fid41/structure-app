"""BS 8666:2005 shape codes used by v1 beams and slabs (spec 25 step 1b).

Source: docs/verification/bs8666-shapes.md, Table 3 and extracts 8.9, 8.10 (the founder's copy
of the CADS "BS 8666:2005 Shapes Guide"). Dimensions are OUTSIDE dimensions in mm, as scheduled;
the dimension in brackets in Table 3 is the free one. Lengths L are along the centre line, from
the Table 3 formulas with r from Table 2; they are not rounded (no rounding rule in the source).
Shapes: 00 straight, 01 stock length, 11 L-bar, 13 hooked end, 21 U-bar, 26 crank and 51 closed
link (the founder's note 1). Every rule is VERIFY against BS 8666:2005 itself."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from engine.design.errors import DesignInputError
from engine.detailing.bs8666 import bend_data

ShapeCode = Literal["00", "01", "11", "13", "21", "26", "51"]
SHAPE_CODES: tuple[ShapeCode, ...] = ("00", "01", "11", "13", "21", "26", "51")

# Mass per metre of a bar = 0.00617 d² kg/m, d in mm (agreed for spec 25; π/4 × 7850 kg/m³).
MASS_COEFF_KG_PER_M_PER_MM2 = 0.00617
# Straight length between two bends ≥ 4d (BS 8666:2005 Figure 6, cl. 8.10).
STRAIGHT_BETWEEN_BENDS_RATIO = 4.0
# Cranks (cl. 8.9): overall offset ≥ 2d; angled length ≥ 10d (d ≤ 16) or 13d (d > 16).
CRANK_OFFSET_RATIO = 2.0
CRANK_ANGLED_SMALL_RATIO = 10.0
CRANK_ANGLED_LARGE_RATIO = 13.0
CRANK_SMALL_BAR_MAX_MM = 16.0
# Shape 51 minimised length: L = 2A + 2B + max(16d, 160 mm) (Table 3).
LINK_MINIMISED_RATIO = 16.0
LINK_MINIMISED_MIN_MM = 160.0
# Shapes with straight and curved lengths (13): largest practical mandrel 400 mm (Table 3 note 3).
MAX_PRACTICAL_MANDREL_MM = 400.0

DIMENSIONS: Mapping[ShapeCode, tuple[str, ...]] = MappingProxyType(
    {
        "00": ("A",),
        "01": ("A",),
        "11": ("A", "B"),
        "13": ("A", "B", "C"),
        "21": ("A", "B", "C"),
        "26": ("A", "B", "C", "D"),  # D: overall offset of the crank, B: its angled length
        "51": ("A", "B"),  # closed link scheduled in its minimised form
    }
)


@dataclass(frozen=True)
class BarShape:
    """One scheduled bar: shape code, nominal size, dimensions (mm) and its centre-line length."""

    code: ShapeCode
    bar_mm: float
    dims: Mapping[str, float] = field(hash=False)
    length_mm: float

    @property
    def mass_kg(self) -> float:
        return bar_mass_kg(self.bar_mm, self.length_mm)


def bar_mass_kg(bar_mm: float, length_mm: float) -> float:
    """Mass of a bar of nominal size d and length L: 0.00617 d² kg/m × L."""
    return MASS_COEFF_KG_PER_M_PER_MM2 * bar_mm**2 * length_mm / 1000.0


def shape(code: ShapeCode, bar_mm: float, **dims: float) -> BarShape:
    """The bar of a shape code with its Table 3 length, after checking the shape's rules."""
    if code not in DIMENSIONS:
        raise DesignInputError(f"shape code {code} is not one of {', '.join(SHAPE_CODES)}")
    needed = DIMENSIONS[code]
    if set(dims) != set(needed):
        raise DesignInputError(
            f"shape {code} takes dimensions {', '.join(needed)}, got {sorted(dims)}"
        )
    for name, value in dims.items():
        if not value > 0:
            raise DesignInputError(f"shape {code}: {name} must be more than 0 mm, got {value:g}")
    d = bar_mm
    row = bend_data(d)
    r, p = row.radius_mm, row.end_projection_mm
    a = dims["A"]
    if code in ("00", "01"):
        length = a
    elif code == "11":
        _at_least(code, dims, ("A", "B"), p, "P")
        length = a + dims["B"] - 0.5 * r - d
    elif code == "13":
        b = dims["B"]  # bend diameter
        _at_least(code, dims, ("B",), 2 * (r + d), "2(r + d)")
        if b > MAX_PRACTICAL_MANDREL_MM:
            raise DesignInputError(
                f"shape 13: bend diameter B {b:g} mm is above the largest practical "
                f"{MAX_PRACTICAL_MANDREL_MM:g} mm (Table 3 note 3)"
            )
        _at_least(code, dims, ("A", "C"), max(p, b / 2 + 5 * d), "P and B/2 + 5d")
        length = a + 0.57 * b + dims["C"] - 1.6 * d
    elif code == "21":
        _at_least(code, dims, ("A", "C"), p, "P")
        _at_least(
            code, dims, ("B",), 2 * (r + d) + STRAIGHT_BETWEEN_BENDS_RATIO * d, "2(r + d) + 4d"
        )
        length = a + dims["B"] + dims["C"] - r - 2 * d
    elif code == "26":
        _at_least(code, dims, ("A", "C"), p, "P")
        small = d <= CRANK_SMALL_BAR_MAX_MM
        ratio = CRANK_ANGLED_SMALL_RATIO if small else CRANK_ANGLED_LARGE_RATIO
        _at_least(code, dims, ("B",), ratio * d, f"{ratio:g}d (cl. 8.9)")
        _at_least(code, dims, ("D",), CRANK_OFFSET_RATIO * d, "2d (cl. 8.9)")
        if dims["D"] >= dims["B"]:
            raise DesignInputError(
                f"shape 26: offset D {dims['D']:g} mm must be less than the angled length "
                f"B {dims['B']:g} mm"
            )
        length = a + dims["B"] + dims["C"]  # Table 3 approximate formula (note 1)
    else:  # 51: closed rectangular link, minimised form
        inner = 2 * (r + d) + STRAIGHT_BETWEEN_BENDS_RATIO * d
        _at_least(code, dims, ("A", "B"), inner, "2(r + d) + 4d")
        length = 2 * a + 2 * dims["B"] + max(LINK_MINIMISED_RATIO * d, LINK_MINIMISED_MIN_MM)
    return BarShape(code, d, MappingProxyType(dict(dims)), length)


def _at_least(
    code: str, dims: Mapping[str, float], names: tuple[str, ...], limit_mm: float, rule: str
) -> None:
    for name in names:
        if dims[name] < limit_mm - 1e-9:
            raise DesignInputError(
                f"shape {code}: {name} {dims[name]:g} mm is less than {rule} = {limit_mm:g} mm "
                "(BS 8666:2005 Table 3)"
            )
