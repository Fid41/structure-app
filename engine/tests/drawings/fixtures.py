"""The drawing tests' building (spec 26): the designed 4-storey fixture on pads
(`detailing.test_column_runs`) with a grid on its column lines (founder: grids on one
fixture), so plans show grid lines and bubbles. Grids are never read by analysis or design.

Grid G1: lines A, B, C at x = 0, 6000, 12000 and 1, 2, 3 at y = 0, 4500, 9000 (mm).
"""

from detailing.test_column_runs import designed, founded
from engine.model.geometry import Grid, GridLine
from engine.model.project import Project

GRID = Grid(
    id="G1",
    lines=(
        *(
            GridLine(label=label, axis="x", offset_mm=x)
            for label, x in zip("ABC", (0.0, 6000.0, 12000.0), strict=True)
        ),
        *(
            GridLine(label=label, axis="y", offset_mm=y)
            for label, y in zip("123", (0.0, 4500.0, 9000.0), strict=True)
        ),
    ),
)


def gridded_building() -> Project:
    return designed(founded()).model_copy(update={"grids": (GRID,)})
