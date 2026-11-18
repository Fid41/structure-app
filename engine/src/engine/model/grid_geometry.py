"""Plan geometry of grids for the canvas (spec 09 step 3, unit 3.5a).

World coordinates in mm, plan y up. A grid has local axes u (its x axis) and v (its y
axis), rotated by `angle_deg` anticlockwise about the grid origin. An "x" line at offset
a is the line u = a, running along v; a "y" line at offset b is v = b, running along u.

Line length (founder, unit 3.5): each line spans the offsets of the lines on the other
axis and extends `GRID_OVERHANG_mm` past the outermost of them, so its bubbles sit
outside the building. When the other axis has fewer than 2 lines, the span runs from the
grid origin over max(own-axis span, `GRID_LONE_AXIS_MIN_LENGTH_mm`), widened to take in
the one line there if it lies outside, then the same overhang applies.

Dimension strings: per axis with at least 2 lines, a bay chain (row 0) and, with more
than one bay, an overall dimension (row 1), anchored at the lines' start points (the
bottom for x lines, the left for y lines). The UI places the rows outside the bubbles by
a screen distance; the engine gives the anchors, the chain direction, the outward
direction, the text angle and the text.

Display geometry only: never used for engineering.
"""

import itertools
import math
from dataclasses import dataclass
from typing import Literal

from engine.model.geometry import Grid, GridAxis, GridLine

# Practice values (founder, unit 3.5), not code values.
GRID_OVERHANG_mm = 1500.0
GRID_LONE_AXIS_MIN_LENGTH_mm = 10_000.0

DimensionKind = Literal["bays", "overall"]


@dataclass(frozen=True)
class Point:
    x_mm: float
    y_mm: float


@dataclass(frozen=True)
class Vector:
    """A unit vector in plan (y up)."""

    x: float
    y: float


@dataclass(frozen=True)
class LineGeometry:
    label: str
    axis: GridAxis
    start: Point  # the bottom end of an x line, the left end of a y line (unrotated)
    end: Point
    direction: Vector  # start to end


@dataclass(frozen=True)
class DimensionRow:
    axis: GridAxis  # the lines measured: "x" lines give the bottom chain
    kind: DimensionKind
    row: int  # 0 nearest the bubbles
    points: tuple[Point, ...]  # anchors, in line order
    lengths_mm: tuple[float, ...]  # between consecutive anchors
    direction: Vector  # along the chain
    outward: Vector  # away from the grid
    text_angle_deg: float  # anticlockwise in plan, kept readable (-90, 90]


@dataclass(frozen=True)
class GridGeometry:
    lines: tuple[LineGeometry, ...]
    dimensions: tuple[DimensionRow, ...]


@dataclass(frozen=True)
class Extent:
    min_x_mm: float
    min_y_mm: float
    max_x_mm: float
    max_y_mm: float


def _axes(grid: Grid) -> tuple[Vector, Vector]:
    """Unit vectors of the grid's u and v axes in plan."""
    angle_rad = math.radians(grid.angle_deg)
    cos, sin = math.cos(angle_rad), math.sin(angle_rad)
    return Vector(cos, sin), Vector(-sin, cos)


def world_point(grid: Grid, u_mm: float, v_mm: float) -> Point:
    """The plan point at grid coordinates (u, v) from the grid origin."""
    eu, ev = _axes(grid)
    return Point(
        grid.origin_x_mm + u_mm * eu.x + v_mm * ev.x,
        grid.origin_y_mm + u_mm * eu.y + v_mm * ev.y,
    )


def _offsets(grid: Grid, axis: GridAxis) -> list[float]:
    return [line.offset_mm for line in grid.lines if line.axis == axis]


def _span_mm(own: list[float], other: list[float]) -> tuple[float, float]:
    """From and to (along the line, from the grid origin) of every line on one axis."""
    if len(other) >= 2:
        low, high = min(other), max(other)
    else:
        own_span_mm = max(own) - min(own) if own else 0.0
        low, high = 0.0, max(own_span_mm, GRID_LONE_AXIS_MIN_LENGTH_mm)
        for offset_mm in other:
            low, high = min(low, offset_mm), max(high, offset_mm)
    return low - GRID_OVERHANG_mm, high + GRID_OVERHANG_mm


def readable_angle_deg(angle_deg: float) -> float:
    """The angle turned by 180° where needed so text never reads upside down."""
    while angle_deg > 90:
        angle_deg -= 180
    while angle_deg <= -90:
        angle_deg += 180
    return angle_deg


def _line(grid: Grid, line: GridLine, span_mm: tuple[float, float]) -> LineGeometry:
    eu, ev = _axes(grid)
    low, high = span_mm
    if line.axis == "x":
        start = world_point(grid, line.offset_mm, low)
        end = world_point(grid, line.offset_mm, high)
        return LineGeometry(line.label, line.axis, start, end, ev)
    start = world_point(grid, low, line.offset_mm)
    end = world_point(grid, high, line.offset_mm)
    return LineGeometry(line.label, line.axis, start, end, eu)


def _dimension_rows(grid: Grid, axis: GridAxis, lines: list[LineGeometry]) -> list[DimensionRow]:
    """Bay chain and overall dimension of the lines on one axis (at least 2 lines)."""
    if len(lines) < 2:
        return []
    eu, ev = _axes(grid)
    offsets = _offsets(grid, axis)
    if axis == "x":  # chain along u at the bottom ends, outward = -v
        direction, outward, angle = eu, Vector(-ev.x, -ev.y), grid.angle_deg
    else:  # chain along v at the left ends, outward = -u
        direction, outward, angle = ev, Vector(-eu.x, -eu.y), grid.angle_deg + 90
    text_angle_deg = readable_angle_deg(angle)
    bays = tuple(after - before for before, after in itertools.pairwise(offsets))
    rows = [
        DimensionRow(
            axis,
            "bays",
            0,
            tuple(line.start for line in lines),
            bays,
            direction,
            outward,
            text_angle_deg,
        )
    ]
    if len(bays) > 1:
        overall = (offsets[-1] - offsets[0],)
        rows.append(
            DimensionRow(
                axis,
                "overall",
                1,
                (lines[0].start, lines[-1].start),
                overall,
                direction,
                outward,
                text_angle_deg,
            )
        )
    return rows


def grid_geometry(grid: Grid) -> GridGeometry:
    """World lines and dimension rows of one grid, lines in the grid's order."""
    xs, ys = _offsets(grid, "x"), _offsets(grid, "y")
    spans = {"x": _span_mm(xs, ys), "y": _span_mm(ys, xs)}
    lines = tuple(_line(grid, line, spans[line.axis]) for line in grid.lines)
    dimensions: list[DimensionRow] = []
    for axis in ("x", "y"):
        dimensions += _dimension_rows(grid, axis, [g for g in lines if g.axis == axis])
    return GridGeometry(lines, tuple(dimensions))


def plan_extent(geometries: list[GridGeometry]) -> Extent | None:
    """Bounding box of every grid line end point; None when there are no lines."""
    points = [p for g in geometries for line in g.lines for p in (line.start, line.end)]
    if not points:
        return None
    return Extent(
        min(p.x_mm for p in points),
        min(p.y_mm for p in points),
        max(p.x_mm for p in points),
        max(p.y_mm for p in points),
    )
