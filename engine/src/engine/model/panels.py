"""Slab panels: closed regions bounded by beams and walls on a storey (spec 10 step 3).

Pure plan geometry in world mm (plan y up). The storey's beams and the segments of every
wall spanning the storey form a planar graph:

- segments are split where a node or the end of another segment lies on them (a beam ending
  part-way along another) and where two segments cross;
- points within `NODE_MERGE_TOLERANCE_mm` are one vertex; collinear overlapping pieces are
  one edge carrying every member id;
- dangling edges (cantilevers, open ends) are removed;
- faces are traced with the face on the left; the outer face of each connected part
  (clockwise, negative area) is not a panel.

A panel's `members` are the beams and walls along its boundary. A slab sits in the panel
whose members equal its `boundary` exactly (founder, unit 3.7); if no panel or more than one
matches, the slab is kept and its panel is reported as broken (spec 12). A closed loop
inside a panel and not connected to it is a panel of its own, not an opening (v1).

Shape: a panel with 4 corners, each within `RIGHT_ANGLE_TOLERANCE_deg` of 90°, is
rectangular, with lx ≤ ly its side lengths (support centrelines); anything else is
irregular. Suggested type: rectangular ly/lx > `ONE_WAY_ASPECT_RATIO` → one-way, else
two-way; irregular panels get type "irregular" (founder), which design refuses (spec 19).
"""

import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from engine.model.elements import Beam, Slab, SlabType, Wall
from engine.model.grid_geometry import Point
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project

PanelShape = Literal["rectangular", "irregular"]

# Suggestion only; the engineer chooses the type (founder, unit 3.7).
# VERIFY: EC2 clause for "one-way when ly/lx > 2" (EN 1992-1-1 cl. 5.3.1(5)?).
# VERIFY: BS 8110-1 clause for the same rule.
ONE_WAY_ASPECT_RATIO = 2.0
# Practice value (engine choice, decisions log): corners this close to 90° count as square.
RIGHT_ANGLE_TOLERANCE_deg = 1.0
IRREGULAR_NOTE = "irregular panel: add a beam to split it into rectangular panels"


@dataclass(frozen=True)
class Panel:
    storey_id: str
    polygon: tuple[Point, ...]  # anticlockwise, collinear corners removed
    members: tuple[str, ...]  # beam / wall ids along the boundary, in walk order
    area_mm2: float
    shape: PanelShape
    lx_mm: float | None  # shorter side (rectangular only)
    ly_mm: float | None  # longer side
    suggested_type: SlabType

    @property
    def member_set(self) -> frozenset[str]:
        return frozenset(self.members)


@dataclass(frozen=True)
class _Segment:
    a: Point
    b: Point
    member: str


# --- the planar graph --------------------------------------------------------------------


def _spans(order: dict[str, int], low_id: str, high_id: str, storey_id: str) -> bool:
    low, high = sorted((order[low_id], order[high_id]))
    return low <= order[storey_id] <= high


def _segments(project: Project, storey_id: str) -> list[_Segment]:
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    order = {s.id: i for i, s in enumerate(project.storeys)}
    segments: list[_Segment] = []
    for e in project.elements:
        if isinstance(e, Beam) and e.storey_id == storey_id:
            segments.append(_Segment(nodes[e.start_node], nodes[e.end_node], e.id))
        elif isinstance(e, Wall) and _spans(order, e.storey_from, e.storey_to, storey_id):
            for start, end in zip(e.polyline, e.polyline[1:], strict=False):
                segments.append(_Segment(nodes[start], nodes[end], e.id))
    return segments


def _cuts(segment: _Segment, others: Sequence[_Segment]) -> list[float]:
    """Parameters (0..1) where `segment` is cut: its ends, other segments' ends lying on it,
    and crossings."""
    a, b = segment.a, segment.b
    dx, dy = b.x_mm - a.x_mm, b.y_mm - a.y_mm
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    cuts = [0.0, 1.0]
    for other in others:
        for p in (other.a, other.b):
            px, py = p.x_mm - a.x_mm, p.y_mm - a.y_mm
            along = px * ux + py * uy
            if abs(px * uy - py * ux) <= NODE_MERGE_TOLERANCE_mm and 0 < along < length:
                cuts.append(along / length)
        ox, oy = other.b.x_mm - other.a.x_mm, other.b.y_mm - other.a.y_mm
        denominator = dx * oy - dy * ox
        if abs(denominator) <= 1e-9 * length * math.hypot(ox, oy):
            continue  # parallel: ends on the line were taken above
        wx, wy = other.a.x_mm - a.x_mm, other.a.y_mm - a.y_mm
        t = (wx * oy - wy * ox) / denominator
        u = (wx * dy - wy * dx) / denominator
        if 0 < t < 1 and 0 <= u <= 1:
            cuts.append(t)
    return sorted(cuts)


class _Graph:
    def __init__(self) -> None:
        self.points: list[Point] = []
        self.members: dict[tuple[int, int], dict[str, None]] = {}  # ordered sets

    def vertex(self, p: Point) -> int:
        for i, q in enumerate(self.points):
            if math.hypot(p.x_mm - q.x_mm, p.y_mm - q.y_mm) <= NODE_MERGE_TOLERANCE_mm:
                return i
        self.points.append(p)
        return len(self.points) - 1

    def add_edge(self, i: int, j: int, member: str) -> None:
        if i != j:
            self.members.setdefault((min(i, j), max(i, j)), {})[member] = None

    def neighbours(self) -> dict[int, set[int]]:
        around: dict[int, set[int]] = {}
        for i, j in self.members:
            around.setdefault(i, set()).add(j)
            around.setdefault(j, set()).add(i)
        return around


def _graph(segments: Sequence[_Segment]) -> _Graph:
    graph = _Graph()
    for i, segment in enumerate(segments):
        others = [s for k, s in enumerate(segments) if k != i]
        a, b = segment.a, segment.b
        vertices = [
            graph.vertex(Point(a.x_mm + t * (b.x_mm - a.x_mm), a.y_mm + t * (b.y_mm - a.y_mm)))
            for t in _cuts(segment, others)
        ]
        for start, end in itertools.pairwise(vertices):
            graph.add_edge(start, end, segment.member)
    return graph


def _pruned(around: dict[int, set[int]]) -> dict[int, set[int]]:
    """Remove dangling edges until every vertex has two or more neighbours."""
    around = {v: set(n) for v, n in around.items()}
    loose = [v for v, n in around.items() if len(n) < 2]
    while loose:
        v = loose.pop()
        for w in around.pop(v, set()):
            around[w].discard(v)
            if len(around[w]) < 2:
                loose.append(w)
    return {v: n for v, n in around.items() if n}


def _faces(graph: _Graph, around: dict[int, set[int]]) -> list[list[int]]:
    """Vertex loops with the face on the left (anticlockwise for a bounded face)."""
    pts = graph.points

    def by_angle(v: int, ends: set[int]) -> list[int]:
        p = pts[v]
        return sorted(ends, key=lambda w: math.atan2(pts[w].y_mm - p.y_mm, pts[w].x_mm - p.x_mm))

    ordered = {v: by_angle(v, n) for v, n in around.items()}
    seen: set[tuple[int, int]] = set()
    faces: list[list[int]] = []
    for v in sorted(ordered):
        for w in ordered[v]:
            if (v, w) in seen:
                continue
            loop: list[int] = []
            u, x = v, w
            while (u, x) not in seen:
                seen.add((u, x))
                loop.append(u)
                ring = ordered[x]
                u, x = x, ring[ring.index(u) - 1]  # the turn just clockwise of coming back
            faces.append(loop)
    return faces


# --- panels ------------------------------------------------------------------------------


def signed_area_mm2(polygon: Sequence[Point]) -> float:
    total = 0.0
    for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        total += p.x_mm * q.y_mm - q.x_mm * p.y_mm
    return total / 2


def _simplified(polygon: Sequence[Point]) -> tuple[Point, ...]:
    """Drop corners lying on the line through their neighbours (T-junction points)."""
    points = list(polygon)
    changed = True
    while changed and len(points) > 3:
        changed = False
        for i, p in enumerate(points):
            before, after = points[i - 1], points[(i + 1) % len(points)]
            dx, dy = after.x_mm - before.x_mm, after.y_mm - before.y_mm
            length = math.hypot(dx, dy)
            off = abs((p.x_mm - before.x_mm) * dy - (p.y_mm - before.y_mm) * dx) / length
            if off <= NODE_MERGE_TOLERANCE_mm:
                del points[i]
                changed = True
                break
    return tuple(points)


def _rectangle_sides(polygon: Sequence[Point]) -> tuple[float, float] | None:
    if len(polygon) != 4:
        return None
    sides: list[float] = []
    for i, p in enumerate(polygon):
        q, r = polygon[(i + 1) % 4], polygon[(i + 2) % 4]
        ax, ay = q.x_mm - p.x_mm, q.y_mm - p.y_mm
        bx, by = r.x_mm - q.x_mm, r.y_mm - q.y_mm
        corner = math.degrees(math.atan2(abs(ax * by - ay * bx), ax * bx + ay * by))
        if abs(corner - 90.0) > RIGHT_ANGLE_TOLERANCE_deg:
            return None
        sides.append(math.hypot(ax, ay))
    return min(sides[0], sides[1]), max(sides[0], sides[1])


def _panel(storey_id: str, loop: list[int], graph: _Graph) -> Panel:
    raw = [graph.points[v] for v in loop]
    members: dict[str, None] = {}
    for v, w in zip(loop, (*loop[1:], loop[0]), strict=True):
        members.update(graph.members[(min(v, w), max(v, w))])
    polygon = _simplified(raw)
    sides = _rectangle_sides(polygon)
    if sides is None:
        shape: PanelShape = "irregular"
        suggested: SlabType = "irregular"
        lx = ly = None
    else:
        shape = "rectangular"
        lx, ly = sides
        suggested = "one_way" if ly / lx > ONE_WAY_ASPECT_RATIO else "two_way"
    return Panel(
        storey_id=storey_id,
        polygon=polygon,
        members=tuple(members),
        area_mm2=signed_area_mm2(raw),
        shape=shape,
        lx_mm=lx,
        ly_mm=ly,
        suggested_type=suggested,
    )


def detect_panels(project: Project, storey_id: str) -> tuple[Panel, ...]:
    """Every panel on the storey, ordered by centroid (lowest, then leftmost)."""
    graph = _graph(_segments(project, storey_id))
    around = _pruned(graph.neighbours())
    panels = [
        _panel(storey_id, loop, graph)
        for loop in _faces(graph, around)
        if signed_area_mm2([graph.points[v] for v in loop]) > 0
    ]
    return tuple(sorted(panels, key=_order_key))


def _order_key(panel: Panel) -> tuple[float, float]:
    c = _centroid(panel.polygon)
    return round(c.y_mm), round(c.x_mm)


def _centroid(polygon: Sequence[Point]) -> Point:
    area = signed_area_mm2(polygon)
    cx = cy = 0.0
    for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        cross = p.x_mm * q.y_mm - q.x_mm * p.y_mm
        cx += (p.x_mm + q.x_mm) * cross
        cy += (p.y_mm + q.y_mm) * cross
    return Point(cx / (6 * area), cy / (6 * area))


def contains(polygon: Sequence[Point], at: Point) -> bool:
    """Point in polygon (even-odd rule)."""
    inside = False
    for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        if (p.y_mm > at.y_mm) != (q.y_mm > at.y_mm):
            x = p.x_mm + (at.y_mm - p.y_mm) * (q.x_mm - p.x_mm) / (q.y_mm - p.y_mm)
            if at.x_mm < x:
                inside = not inside
    return inside


def label_point(polygon: Sequence[Point]) -> Point:
    """The centroid if it lies inside, else the middle of the widest inside stretch of the
    horizontal line through it (an L-shaped panel)."""
    centre = _centroid(polygon)
    if contains(polygon, centre):
        return centre
    xs: list[float] = []
    for p, q in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        if (p.y_mm > centre.y_mm) != (q.y_mm > centre.y_mm):
            xs.append(p.x_mm + (centre.y_mm - p.y_mm) * (q.x_mm - p.x_mm) / (q.y_mm - p.y_mm))
    xs.sort()
    stretches = list(zip(xs[::2], xs[1::2], strict=False))
    left, right = max(stretches, key=lambda s: s[1] - s[0])
    return Point((left + right) / 2, centre.y_mm)


def panel_at(panels: Iterable[Panel], at: Point) -> Panel | None:
    """The innermost panel containing `at` (smallest area), or None."""
    inside = [p for p in panels if contains(p.polygon, at)]
    return min(inside, key=lambda p: p.area_mm2, default=None)


def matching(panels: Iterable[Panel], members: Iterable[str]) -> list[Panel]:
    wanted = frozenset(members)
    return [p for p in panels if p.member_set == wanted]


def slab_panel(project: Project, slab: Slab, panels: Iterable[Panel] | None = None) -> Panel | None:
    """The one panel whose members equal the slab's boundary; None when broken."""
    found = matching(
        detect_panels(project, slab.storey_id) if panels is None else panels, slab.boundary
    )
    return found[0] if len(found) == 1 else None


def type_problem(slab_id: str, slab_type: SlabType, panel: Panel | None) -> str | None:
    """Why `slab_type` does not fit the panel's shape, or None (any type on a broken panel)."""
    if panel is None or (panel.shape == "irregular") == (slab_type == "irregular"):
        return None
    if panel.shape == "irregular":
        return (
            f"{slab_id}: the panel is not rectangular, so its type is irregular ({IRREGULAR_NOTE})"
        )
    return f"{slab_id}: the panel is rectangular; choose one-way or two-way"
