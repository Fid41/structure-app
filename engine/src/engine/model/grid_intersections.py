"""Grid intersections for snapping (spec 09 step 4, unit 3.5).

Within a grid every x line crosses every y line (exactly, from the offsets). Between two
grids a crossing counts only where both lines as drawn (with their overhang) actually meet
(founder, unit 3.5). Points within `NODE_MERGE_TOLERANCE_mm` of each other are one point
whose sources are all the lines through it, so a node placed there (spec 10) can follow
every one of them. Display and interaction geometry only: never used for engineering.
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

from engine.model.geometry import Grid
from engine.model.grid_geometry import LineGeometry, Point, grid_geometry, world_point
from engine.model.project import NODE_MERGE_TOLERANCE_mm

# A crossing parameter this far outside 0..1 still counts (round-off at a line end).
SEGMENT_PARAM_TOLERANCE = 1e-9
# Lines whose directions are this close to parallel do not cross (sin of the angle).
PARALLEL_SIN_TOLERANCE = 1e-12


@dataclass(frozen=True)
class LineRef:
    grid_id: str
    line_label: str


@dataclass(frozen=True)
class Intersection:
    point: Point
    label: str  # "B/2" within a grid; "G1 B × G2 Q" between grids
    sources: tuple[LineRef, ...]


def _crossing(first: LineGeometry, second: LineGeometry) -> Point | None:
    """Where two drawn segments cross, or None (parallel or apart)."""
    d1 = (first.end.x_mm - first.start.x_mm, first.end.y_mm - first.start.y_mm)
    d2 = (second.end.x_mm - second.start.x_mm, second.end.y_mm - second.start.y_mm)
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(denom) <= PARALLEL_SIN_TOLERANCE * math.hypot(*d1) * math.hypot(*d2):
        return None
    q = (second.start.x_mm - first.start.x_mm, second.start.y_mm - first.start.y_mm)
    t = (q[0] * d2[1] - q[1] * d2[0]) / denom
    u = (q[0] * d1[1] - q[1] * d1[0]) / denom
    low, high = -SEGMENT_PARAM_TOLERANCE, 1 + SEGMENT_PARAM_TOLERANCE
    if not (low <= t <= high and low <= u <= high):
        return None
    return Point(first.start.x_mm + t * d1[0], first.start.y_mm + t * d1[1])


def _merged(found: list[Intersection]) -> tuple[Intersection, ...]:
    """Points within the merge tolerance become one (first label, all sources)."""
    cell = NODE_MERGE_TOLERANCE_mm
    buckets: dict[tuple[int, int], list[int]] = {}
    merged: list[Intersection] = []
    for item in found:
        cx, cy = math.floor(item.point.x_mm / cell), math.floor(item.point.y_mm / cell)
        near = next(
            (
                i
                for dx, dy in itertools.product((-1, 0, 1), repeat=2)
                for i in buckets.get((cx + dx, cy + dy), [])
                if math.dist(
                    (merged[i].point.x_mm, merged[i].point.y_mm),
                    (item.point.x_mm, item.point.y_mm),
                )
                <= cell
            ),
            None,
        )
        if near is None:
            buckets.setdefault((cx, cy), []).append(len(merged))
            merged.append(item)
        else:
            first = merged[near]
            sources = tuple(dict.fromkeys((*first.sources, *item.sources)))
            merged[near] = Intersection(first.point, first.label, sources)
    return tuple(merged)


def grid_intersections(grids: Sequence[Grid]) -> tuple[Intersection, ...]:
    """Intersections of the given (visible) grids: within each grid, then between grids."""
    found: list[Intersection] = []
    for grid in grids:
        xs = [line for line in grid.lines if line.axis == "x"]
        ys = [line for line in grid.lines if line.axis == "y"]
        for x, y in itertools.product(xs, ys):
            found.append(
                Intersection(
                    world_point(grid, x.offset_mm, y.offset_mm),
                    f"{x.label}/{y.label}",
                    (LineRef(grid.id, x.label), LineRef(grid.id, y.label)),
                )
            )
    drawn = [(grid, grid_geometry(grid).lines) for grid in grids]
    for (ga, lines_a), (gb, lines_b) in itertools.combinations(drawn, 2):
        for a, b in itertools.product(lines_a, lines_b):
            point = _crossing(a, b)
            if point is not None:
                found.append(
                    Intersection(
                        point,
                        f"{ga.id} {a.label} × {gb.id} {b.label}",
                        (LineRef(ga.id, a.label), LineRef(gb.id, b.label)),
                    )
                )
    return _merged(found)
