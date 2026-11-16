"""Grids, storeys and plan nodes (architecture-context.md §3). Spec 09 adds editing rules."""

from typing import Literal, Self

from pydantic import model_validator

from engine.model.base import Finite, Frozen, Id, Label, Positive, Text

GridType = Literal["orthogonal", "skewed"]
GridAxis = Literal["x", "y"]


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
        labels = [line.label for line in self.lines]
        if len(labels) != len(set(labels)):
            raise ValueError(f"grid {self.id}: line labels must be unique")
        return self


class Storey(Frozen):
    id: Id
    name: Text
    level_mm: Finite
    height_mm: Positive


class Node(Frozen):
    """A plan point shared by all storeys (founder, unit 3.1).

    Columns span storeys at a node; beams connect two nodes on one storey; walls run
    through nodes. Two nodes within 1 mm of each other are rejected by `Project`.
    """

    id: Id
    x_mm: Finite
    y_mm: Finite
