"""Grids, storeys and plan nodes (architecture-context.md §3, spec 09 step 1).

Grid lines on one axis are entered in order with a positive spacing, so their offsets
strictly increase. Storey levels are never input: the engine stacks them from the base
level (a project setting) and the storey heights, lowest storey first (founder, unit 3.4).
"""

import itertools
from collections.abc import Iterable
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from engine.model.base import Finite, Frozen, Id, Label, Text

GridType = Literal["orthogonal", "skewed"]
GridAxis = Literal["x", "y"]

# Practice limits (founder, unit 3.4), not code values.
SKEW_ANGLE_MAX_deg = 90.0  # a skewed grid is rotated by 0 < |angle| < 90°
STOREY_HEIGHT_MAX_mm = 20_000.0

StoreyHeight = Annotated[float, Field(gt=0, le=STOREY_HEIGHT_MAX_mm, allow_inf_nan=False)]


class GridLine(Frozen):
    """A grid line `offset_mm` from the grid origin, across `axis` ("x" lines are at x)."""

    label: Label
    axis: GridAxis
    offset_mm: Finite


class Grid(Frozen):
    """A set of grid lines; a skewed grid is rotated by `angle_deg` about its origin."""

    id: Id
    grid_type: GridType = "orthogonal"
    origin_x_mm: Finite = 0.0
    origin_y_mm: Finite = 0.0
    angle_deg: Finite = 0.0
    lines: tuple[GridLine, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.grid_type == "orthogonal" and self.angle_deg != 0:
            raise ValueError(f"grid {self.id}: an orthogonal grid has angle 0")
        if self.grid_type == "skewed" and not 0 < abs(self.angle_deg) < SKEW_ANGLE_MAX_deg:
            raise ValueError(
                f"grid {self.id}: a skewed grid needs 0 < |angle| < {SKEW_ANGLE_MAX_deg:g}°,"
                f" got {self.angle_deg:g}° (use an orthogonal grid for 0°)"
            )
        labels = [line.label for line in self.lines]
        if len(labels) != len(set(labels)):
            raise ValueError(f"grid {self.id}: line labels must be unique")
        for axis in ("x", "y"):
            on_axis = [line for line in self.lines if line.axis == axis]
            for before, after in itertools.pairwise(on_axis):
                gap_mm = after.offset_mm - before.offset_mm
                if gap_mm <= 0:
                    raise ValueError(
                        f"grid {self.id}: spacing from line {before.label} to {after.label}"
                        f" is {gap_mm:g} mm; it must be more than 0"
                    )
        return self


class Storey(Frozen):
    """A storey; `level_mm` is engine-computed by `stack_storeys`, never input."""

    id: Id
    name: Text
    level_mm: Finite
    height_mm: StoreyHeight


def stacked_levels_mm(base_level_mm: float, heights_mm: Iterable[float]) -> list[float]:
    """level[0] = base level; level[i+1] = level[i] + height[i] (lowest storey first)."""
    levels: list[float] = []
    level_mm = base_level_mm
    for height_mm in heights_mm:
        levels.append(level_mm)
        level_mm += height_mm
    return levels


def stack_storeys(base_level_mm: float, storeys: Iterable[Storey]) -> tuple[Storey, ...]:
    """The storeys in the given order with their levels restacked from the base level."""
    ordered = tuple(storeys)
    levels = stacked_levels_mm(base_level_mm, (s.height_mm for s in ordered))
    return tuple(
        s.model_copy(update={"level_mm": level}) for s, level in zip(ordered, levels, strict=True)
    )


class GridLineRef(Frozen):
    """A grid line a node lies on: grid id + line label (labels are unique per grid)."""

    grid_id: Id
    label: Label


class Node(Frozen):
    """A plan point shared by all storeys (founder, unit 3.1).

    Columns span storeys at a node; beams connect two nodes on one storey; walls run
    through nodes. Two nodes within 1 mm of each other are rejected by `Project`.
    `grid_lines` are the grid lines the node was placed on (engine-found, spec 10 step 1b);
    step 2 makes the node follow them when the grid is edited (founder).
    """

    id: Id
    x_mm: Finite
    y_mm: Finite
    grid_lines: tuple[GridLineRef, ...] = ()
