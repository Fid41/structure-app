"""Nodes follow grid edits (spec 10 step 2a, founder; open item 3.4).

A node records the grid lines it was placed on (`Node.grid_lines`). After a grid edit:
- a node on lines of two different grids goes to where those two (edited) lines cross;
- otherwise its coordinates in its grid's frame are taken before the edit, every coordinate
  on a referenced line becomes that line's new offset, the others stay, and the point is
  placed with the edited grid (so an origin move or a new angle carries the node along);
- references to lines that no longer exist are dropped and the node stays where it is.
- the tip node of a free beam end (spec 10 step 2d) has no grid lines: it moves by the same
  displacement as its beam's start node, so the cantilever keeps its length and direction.
Columns, beams and walls follow because they reference nodes. Two nodes that end up within
1 mm of each other are refused by the model check (founder).
"""

import math

from engine.model.elements import Beam
from engine.model.geometry import Grid, GridLineRef, Node
from engine.model.grid_geometry import Point, Vector, world_point
from engine.model.project import Project

# Lines this close to parallel have no usable crossing (|sin| of the angle between them).
PARALLEL_SIN = 1e-9


def grid_local(grid: Grid, x_mm: float, y_mm: float) -> tuple[float, float]:
    """(u, v) of a plan point in the grid's frame."""
    angle = math.radians(grid.angle_deg)
    dx, dy = x_mm - grid.origin_x_mm, y_mm - grid.origin_y_mm
    return dx * math.cos(angle) + dy * math.sin(angle), -dx * math.sin(angle) + dy * math.cos(angle)


def _offset(grid: Grid, ref: GridLineRef) -> tuple[str, float] | None:
    for line in grid.lines:
        if line.label == ref.label:
            return line.axis, line.offset_mm
    return None


def _line(grid: Grid, axis: str, offset_mm: float) -> tuple[Point, Vector]:
    """A point on the (infinite) line and its direction."""
    angle = math.radians(grid.angle_deg)
    eu, ev = Vector(math.cos(angle), math.sin(angle)), Vector(-math.sin(angle), math.cos(angle))
    if axis == "x":
        return world_point(grid, offset_mm, 0.0), ev
    return world_point(grid, 0.0, offset_mm), eu


def _crossing(first: tuple[Point, Vector], second: tuple[Point, Vector]) -> Point | None:
    (p, d), (q, e) = first, second
    det = d.x * e.y - d.y * e.x
    if abs(det) < PARALLEL_SIN:
        return None
    t = ((q.x_mm - p.x_mm) * e.y - (q.y_mm - p.y_mm) * e.x) / det
    return Point(p.x_mm + t * d.x, p.y_mm + t * d.y)


def _followed(node: Node, before: dict[str, Grid], after: dict[str, Grid]) -> Node:
    live = [
        (ref, found)
        for ref in node.grid_lines
        if ref.grid_id in before
        and ref.grid_id in after
        and (found := _offset(after[ref.grid_id], ref)) is not None
    ]
    if not live or all(before[ref.grid_id] == after[ref.grid_id] for ref, _ in live):
        return node  # its grids did not change: no float round trip
    grids = list(dict.fromkeys(ref.grid_id for ref, _ in live))
    if len(grids) >= 2:
        first = next(item for item in live if item[0].grid_id == grids[0])
        second = next(item for item in live if item[0].grid_id == grids[1])
        point = _crossing(_line(after[grids[0]], *first[1]), _line(after[grids[1]], *second[1]))
        if point is not None:
            return node.model_copy(update={"x_mm": point.x_mm, "y_mm": point.y_mm})
    grid_id = grids[0]
    u_mm, v_mm = grid_local(before[grid_id], node.x_mm, node.y_mm)
    for ref, (axis, offset_mm) in live:
        if ref.grid_id != grid_id:
            continue
        if axis == "x":
            u_mm = offset_mm
        else:
            v_mm = offset_mm
    point = world_point(after[grid_id], u_mm, v_mm)
    return node.model_copy(update={"x_mm": point.x_mm, "y_mm": point.y_mm})


def nodes_following_grids(before: Project, after: Project) -> Project:
    """`after` (a grid edit of `before`) with every node moved to follow its grid lines."""
    if before.grids == after.grids:
        return after
    old = {g.id: g for g in before.grids}
    new = {g.id: g for g in after.grids}
    nodes = _tips_following_roots(after, tuple(_followed(n, old, new) for n in after.nodes))
    return after if nodes == after.nodes else after.model_copy(update={"nodes": nodes})


def _tips_following_roots(project: Project, moved: tuple[Node, ...]) -> tuple[Node, ...]:
    """Free-end tips without grid lines moved by their beam's start-node displacement."""
    before = {n.id: n for n in project.nodes}
    after = {n.id: n for n in moved}
    shift: dict[str, tuple[float, float]] = {}
    for e in project.elements:
        if not isinstance(e, Beam) or e.end_condition != "free" or e.end_node in shift:
            continue
        if before[e.end_node].grid_lines:
            continue
        root_before, root_after = before[e.start_node], after[e.start_node]
        dx, dy = root_after.x_mm - root_before.x_mm, root_after.y_mm - root_before.y_mm
        if dx or dy:
            shift[e.end_node] = (dx, dy)
    return tuple(
        n.model_copy(update={"x_mm": n.x_mm + shift[n.id][0], "y_mm": n.y_mm + shift[n.id][1]})
        if n.id in shift
        else n
        for n in moved
    )
