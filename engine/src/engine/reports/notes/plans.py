"""Plans in the Structural Notes (spec 24 step 24c-1): the structural layout (every storey and
the foundations), the plans opening Modules 3-7, and each element's key plan. Drawn from the
engine's own plan geometry (the outlines the app's plan shows) at a stated standard scale,
black on white; names placed clear of every outline and of each other, as drawing labels are.
"""

import itertools
import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from reportlab.graphics.shapes import Circle as RCircle
from reportlab.graphics.shapes import Drawing, Group, Line, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.units import mm

from engine.calc_trace.display import length_text
from engine.drawings.placement import Board
from engine.drawings.scene import Anchor, Circle, Leader, Polyline, Text
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.element_geometry import element_plans, wall_plans
from engine.model.elements import Beam, Slab
from engine.model.foundation_geometry import foundation_plans
from engine.model.grid_geometry import Point, grid_geometry
from engine.model.panels import detect_panels, label_point, matching
from engine.model.project import Project
from engine.reports.fonts import SANS
from engine.units import mm_to_length

STANDARD_SCALES = (50, 100, 200, 250, 500, 1000, 2000)  # 1:n, largest first that fits
TEXT_mm = 2.0  # name height on paper
BUBBLE_mm = 3.0  # grid bubble radius on paper (as member drawings)
HATCH_mm = 1.5  # spacing of the highlight hatch on paper
WEIGHT_mm = {"faint": 0.1, "normal": 0.25, "strong": 0.5, "highlight": 0.7, "grid": 0.13}
LEADER_STEPS_mm = (0.0, 3.0, 6.0, 10.0, 15.0)
DIM_FIRST_mm = 2 * BUBBLE_mm + 2.0  # first dimension row beyond a line's end (outside the bubble)
ROW_PITCH_mm = 5.0  # between the bay row and the overall row
TICK_mm = 0.8
MARGIN_mm = DIM_FIRST_mm + ROW_PITCH_mm + 3.5  # paper round the world extent (any grid angle)
OVERRUN_mm = 6.0  # grid line beyond the outermost member before its bubble (founder)
DIRECTIONS = 8

Pts = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Shape:
    element_id: str
    kind: str  # slab, beam, column, wall, foundation
    outlines: tuple[tuple[Point, ...], ...]
    label_at: Point


def storey_shapes(project: Project, storey_id: str) -> list[Shape]:
    """Every slab, beam, column and wall of a storey, slabs first (drawn underneath)."""
    panels = detect_panels(project, storey_id)
    shapes: list[Shape] = []
    for e in project.elements:
        if not isinstance(e, Slab) or e.storey_id != storey_id:
            continue
        if e.cantilever is not None:
            beam = next(b for b in project.elements if b.id == e.boundary[0])
            assert isinstance(beam, Beam)
            polygon: tuple[Point, ...] | None = cantilever_outline(project, beam, e.cantilever)
        else:
            found = matching(panels, e.boundary)
            polygon = found[0].polygon if len(found) == 1 else None
        if polygon:
            shapes.append(Shape(e.id, "slab", (polygon,), label_point(polygon)))
    columns, beams = element_plans(project)
    shapes += [
        Shape(b.beam.id, "beam", (b.outline,), b.label_point)
        for b in beams
        if b.beam.storey_id == storey_id
    ]
    shapes += [
        Shape(w.wall.id, "wall", w.outlines, w.label_point)
        for w in wall_plans(project)
        if storey_id in w.storey_ids
    ]
    shapes += [
        Shape(c.column.id, "column", (c.outline,), c.centre)
        for c in columns
        if storey_id in c.storey_ids
    ]
    return shapes


def foundation_shapes(project: Project) -> list[Shape]:
    """Every footing, and the columns and walls they carry (the lowest storey's)."""
    shapes = [
        Shape(f.foundation.id, "foundation", f.outlines, f.label_point)
        for f in foundation_plans(project)
    ]
    if project.storeys:
        lowest = project.storeys[0].id
        shapes += [s for s in storey_shapes(project, lowest) if s.kind in ("column", "wall")]
    return shapes


def _grid_lines(project: Project, shapes: Sequence[Shape]) -> list[tuple[str, Point, Point, Point]]:
    """Each visible grid line (label, trimmed start, trimmed end, the engine's start) cut to
    the plan's members: from the first to the last outline point along it (the engine's own
    ends when there is nothing to cut to). The book draws it `OVERRUN_mm` further on paper,
    not the engine's 1.5 m (founder); the app's plan keeps the engine's ends."""
    hidden = set(project.view.hidden_grid_ids)
    points = [q for s in shapes for o in s.outlines for q in o]
    out = []
    for g in project.grids:
        if g.id in hidden:
            continue
        for ln in grid_geometry(g).lines:
            d = ln.direction
            ts = [(q.x_mm - ln.start.x_mm) * d.x + (q.y_mm - ln.start.y_mm) * d.y for q in points]
            if len(ts) < 2 or max(ts) - min(ts) <= 0:
                out.append((ln.label, ln.start, ln.end, ln.start))
                continue
            at = [
                Point(ln.start.x_mm + d.x * t, ln.start.y_mm + d.y * t) for t in (min(ts), max(ts))
            ]
            out.append((ln.label, at[0], at[1], ln.start))
    return out


def extent(project: Project, shapes: Sequence[Shape]) -> tuple[float, float, float, float]:
    """World extent (mm) of the shapes and the grid lines cut to them."""
    points = [p for s in shapes for o in s.outlines for p in o]
    points += [p for _, a, b, _ in _grid_lines(project, shapes) for p in (a, b)]
    if not points:
        return 0.0, 0.0, 1000.0, 1000.0
    xs, ys = [p.x_mm for p in points], [p.y_mm for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def fitting_scale(
    extents: Sequence[tuple[float, float, float, float]], width_mm: float, height_mm: float
) -> int:
    """The largest standard scale at which every extent fits the box, room for bubbles left."""
    room = 2 * (MARGIN_mm + OVERRUN_mm)
    for scale in STANDARD_SCALES:
        if all(
            (x1 - x0) / scale + room <= width_mm and (y1 - y0) / scale + room <= height_mm
            for x0, y0, x1, y1 in extents
        ):
            return scale
    return STANDARD_SCALES[-1]


def _hatch(polygon: Pts) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """45° hatch lines clipped to a polygon (paper mm): even-odd crossings of each line."""
    turn = math.radians(-45.0)
    c, s = math.cos(turn), math.sin(turn)
    rotated = [(x * c - y * s, x * s + y * c) for x, y in polygon]
    ys = [p[1] for p in rotated]
    out = []
    y = math.floor(min(ys) / HATCH_mm) * HATCH_mm + HATCH_mm / 2
    while y < max(ys):
        xs = []
        for (x0, y0), (x1, y1) in zip(rotated, rotated[1:] + rotated[:1], strict=True):
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for a, b in zip(xs[::2], xs[1::2], strict=False):
            out.append(((a * c + y * s, -a * s + y * c), (b * c + y * s, -b * s + y * c)))
        y += HATCH_mm
    return out


@dataclass
class _Plan:
    """A plan being laid out in paper mm: lines with their weights, grid bubbles, and names
    placed on a Board so none overlaps an outline or another name."""

    to_paper: tuple[float, float, int]  # x0, y0 of the world extent and the scale
    board: Board
    lines: list[tuple[Pts, str, bool, bool]]  # points, weight, closed, dashed
    texts: list[Text]
    leaders: list[Leader]
    bubbles: list[tuple[tuple[float, float], str]]
    figures: list[Text]  # dimension figures (grid bays and overall)
    drawn_start: dict[tuple[float, float], tuple[float, float]]  # engine start -> paper start

    def paper(self, p: Point) -> tuple[float, float]:
        x0, y0, scale = self.to_paper
        edge = MARGIN_mm + OVERRUN_mm
        return (p.x_mm - x0) / scale + edge, (p.y_mm - y0) / scale + edge

    def line(self, points: Pts, weight: str, closed: bool = True, dashed: bool = False) -> None:
        self.lines.append((points, weight, closed, dashed))
        self.board.add(Polyline(f"l{len(self.lines)}", "outline", points, closed))

    def name(self, text: str, at: tuple[float, float], key: str) -> None:
        """`text` at the first clear place round `at`: on it, then in rings outward with a
        leader; the last ring if nothing is clear."""
        last: tuple[Text, Leader | None] | None = None
        for distance in LEADER_STEPS_mm:
            for k in range(DIRECTIONS if distance else 1):
                a = 2 * math.pi * k / DIRECTIONS
                x, y = at[0] + distance * math.cos(a), at[1] + distance * math.sin(a)
                anchor: Anchor = (
                    "middle"
                    if abs(math.cos(a)) < 0.5 or not distance
                    else ("start" if math.cos(a) > 0 else "end")
                )
                t = Text(f"name:{key}", text, (x, y - TEXT_mm / 3), TEXT_mm, anchor)
                leader = Leader(f"leader:{key}", (at, (x, y))) if distance else None
                last = (t, leader)
                if self.board.clear(t.box(), None if leader is None else (at, (x, y))):
                    return self._keep(t, leader)
        assert last is not None
        self._keep(last[0], last[1])

    def _keep(self, t: Text, leader: Leader | None) -> None:
        self.texts.append(t)
        self.board.add(t)
        if leader is not None:
            self.leaders.append(leader)
            self.board.add(leader)


def lay_out(
    project: Project,
    shapes: Sequence[Shape],
    scale: int,
    world: tuple[float, float, float, float],
    *,
    strong: Collection[str] = (),
    highlight: Collection[str] = (),
    named: Collection[str] | None = None,
    faint: bool = False,
    dimensions: bool = False,
) -> "_Plan":
    """A plan of `shapes` at 1:`scale`. `strong`: element kinds drawn heavier (a module's
    plan); `highlight`: element ids drawn heaviest and hatched (a key plan); `named`: the
    element ids named (None: all); `faint`: thin outlines for everything not highlighted."""
    p = _Plan((world[0], world[1], scale), Board(), [], [], [], [], [], {})
    for label, a, b, engine_start in _grid_lines(project, shapes):
        start, end = p.paper(a), p.paper(b)
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        start = (start[0] - ux * OVERRUN_mm, start[1] - uy * OVERRUN_mm)
        end = (end[0] + ux * OVERRUN_mm, end[1] + uy * OVERRUN_mm)
        p.drawn_start[(engine_start.x_mm, engine_start.y_mm)] = start
        p.line((start, end), "grid", closed=False, dashed=True)
        for (x, y), sign in ((start, -1), (end, 1)):
            centre = (x + sign * ux * BUBBLE_mm, y + sign * uy * BUBBLE_mm)
            p.bubbles.append((centre, label))
            p.board.add(Circle(f"bubble:{label}", "grid", centre, BUBBLE_mm))
    if dimensions:
        _dimensions(p, project)
    for s in shapes:
        weight = (
            "highlight"
            if s.element_id in highlight
            else "faint"
            if faint
            else "strong"
            if s.kind in strong
            else "normal"
        )
        for o in s.outlines:
            points = tuple(p.paper(q) for q in o)
            p.line(points, weight)
            if s.element_id in highlight:
                for h in _hatch(points):
                    p.lines.append((h, "faint", False, False))
    for s in shapes:
        if named is None or s.element_id in named:
            p.name(s.element_id, p.paper(s.label_at), s.element_id)
    return p


def plan(
    project: Project,
    shapes: Sequence[Shape],
    scale: int,
    world: tuple[float, float, float, float],
    *,
    strong: Collection[str] = (),
    highlight: Collection[str] = (),
    named: Collection[str] | None = None,
    faint: bool = False,
    dimensions: bool = False,
) -> Drawing:
    """The plan laid out by `lay_out`, as a drawing for the book."""
    p = lay_out(
        project,
        shapes,
        scale,
        world,
        strong=strong,
        highlight=highlight,
        named=named,
        faint=faint,
        dimensions=dimensions,
    )
    x0, y0, x1, y1 = world
    edge = 2 * (MARGIN_mm + OVERRUN_mm)
    return _drawing(p, (x1 - x0) / scale + edge, (y1 - y0) / scale + edge)


def _dimensions(p: _Plan, project: Project) -> None:
    """Each visible grid's bay and overall dimensions (the grid geometry's own rows: lengths
    and directions from the engine), outside the bubbles at the bottom and left."""
    hidden, unit = set(project.view.hidden_grid_ids), project.settings.length_unit
    for g in project.grids:
        if g.id in hidden:
            continue
        for row in grid_geometry(g).dimensions:
            d, o = (row.direction.x, row.direction.y), (row.outward.x, row.outward.y)
            gap = DIM_FIRST_mm + row.row * ROW_PITCH_mm
            pts = [p.drawn_start[(q.x_mm, q.y_mm)] for q in row.points]  # the drawn line ends
            pts = [(x + o[0] * gap, y + o[1] * gap) for x, y in pts]
            p.line((pts[0], pts[-1]), "faint", closed=False)
            for x, y in pts:
                tick = ((d[0] + o[0]) * TICK_mm, (d[1] + o[1]) * TICK_mm)
                p.line(((x - tick[0], y - tick[1]), (x + tick[0], y + tick[1])), "normal", False)
            for (a, b), length in zip(itertools.pairwise(pts), row.lengths_mm, strict=True):
                up = (
                    -math.sin(math.radians(row.text_angle_deg)),
                    math.cos(math.radians(row.text_angle_deg)),
                )
                at = ((a[0] + b[0]) / 2 + up[0] * 0.8, (a[1] + b[1]) / 2 + up[1] * 0.8)  # above
                text = length_text(mm_to_length(length, unit), unit)
                figure = Text(
                    f"dim:{g.id}:{row.axis}:{row.row}:{len(p.figures)}",
                    text,
                    at,
                    TEXT_mm,
                    "middle",
                    row.text_angle_deg,
                )
                p.figures.append(figure)
                p.board.add(figure)


def _turn(at: tuple[float, float], angle_deg: float) -> tuple[float, ...]:
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    return (c, s, -s, c, at[0], at[1])


def _drawing(p: _Plan, width_mm: float, height_mm: float) -> Drawing:
    out = Drawing(width_mm * mm, height_mm * mm)
    group = Group(transform=(mm, 0, 0, mm, 0, 0))
    for points, weight, closed, dashed in p.lines:
        flat = [v for q in (*points, *(points[:1] if closed else ())) for v in q]
        line = PolyLine(flat, strokeColor=colors.black, strokeWidth=WEIGHT_mm[weight])
        if dashed:
            line.strokeDashArray = [4, 1, 0.5, 1]
        group.add(line)
    for (x, y), label in p.bubbles:
        group.add(
            RCircle(
                x,
                y,
                BUBBLE_mm,
                fillColor=colors.white,
                strokeColor=colors.black,
                strokeWidth=WEIGHT_mm["grid"],
            )
        )
        group.add(
            String(x, y - TEXT_mm / 3, label, fontName=SANS, fontSize=TEXT_mm, textAnchor="middle")
        )
    for leader in p.leaders:
        (ax, ay), (bx, by) = leader.points
        group.add(Line(ax, ay, bx, by, strokeColor=colors.black, strokeWidth=WEIGHT_mm["faint"]))
    for t in p.texts:
        group.add(String(*t.at, t.text, fontName=SANS, fontSize=t.height_mm, textAnchor=t.anchor))
    for f in p.figures:
        turned = Group(transform=_turn(f.at, f.angle_deg))
        turned.add(String(0, 0, f.text, fontName=SANS, fontSize=f.height_mm, textAnchor="middle"))
        group.add(turned)
    out.add(group)
    return out
