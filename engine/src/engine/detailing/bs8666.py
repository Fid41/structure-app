"""BS 8666:2005 Table 2: minimum scheduling radius r, minimum former diameter M and minimum end
projections P, by nominal bar size (spec 25). Source: docs/verification/bs8666-shapes.md (the
founder's copy of the CADS "BS 8666:2005 Shapes Guide", reproduced from BSI material)."""

from dataclasses import dataclass
from types import MappingProxyType

from engine.design.errors import DesignInputError


@dataclass(frozen=True)
class BendData:
    radius_mm: float  # r, minimum scheduling radius
    former_mm: float  # M, minimum former (mandrel) diameter
    end_projection_mm: float  # P, general (min 5d straight; links with a bend ≥ 150°)
    link_end_projection_mm: float  # P, links with a bend < 150° (min 10d straight)


# BS 8666:2005 Table 2 (d = 6 … 50 mm). For d ≤ 12 the general P is governed by bending practice
# (note a). These radii are for BS 4449 B500 steel; fy 410 bars use the same (founder, VERIFY).
TABLE_2 = MappingProxyType(
    {
        6.0: BendData(12.0, 24.0, 110.0, 110.0),
        8.0: BendData(16.0, 32.0, 115.0, 115.0),
        10.0: BendData(20.0, 40.0, 120.0, 130.0),
        12.0: BendData(24.0, 48.0, 125.0, 160.0),
        16.0: BendData(32.0, 64.0, 130.0, 210.0),
        20.0: BendData(70.0, 140.0, 190.0, 290.0),
        25.0: BendData(87.0, 175.0, 240.0, 365.0),
        32.0: BendData(112.0, 224.0, 305.0, 465.0),
        40.0: BendData(140.0, 280.0, 380.0, 580.0),
        50.0: BendData(175.0, 350.0, 475.0, 725.0),
    }
)
TABLE_2_REF = "BS 8666:2005 Table 2"


def bend_data(bar_mm: float) -> BendData:
    """Table 2 row of a nominal bar size; other sizes are refused."""
    row = TABLE_2.get(float(bar_mm))
    if row is None:
        sizes = ", ".join(f"{d:g}" for d in TABLE_2)
        raise DesignInputError(f"BS 8666 Table 2 gives bar sizes {sizes} mm, got {bar_mm:g}")
    return row
