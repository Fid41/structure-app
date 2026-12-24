"""Drawing scene (spec 26): vector primitives in paper mm, grouped into views.

A view's items are drawn at its own scale (1:`scale`) with y up and the view's origin at
model (0, 0); the sheet layout places views (spec 26 steps 2 and 3). Every primitive has a
stable semantic id ("label:supportB:top:1", never a list position), so a drawing edit keyed
by it survives a re-design. Text widths come from the PDF's own font metrics, so the editor
and the PDF agree on where labels sit.
"""

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Literal, Protocol

from reportlab.pdfbase.pdfmetrics import getAscentDescent, stringWidth

from engine.design.errors import DesignInputError
from engine.reports.fonts import SANS, register_fonts

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1
Segment = tuple[Point, Point]
Layer = Literal["concrete", "outline", "grid", "bar", "link", "dimension", "leader", "text"]
Anchor = Literal["start", "middle", "end"]
LABEL_HEIGHT_mm = 2.5  # paper mm (drafting practice)
DIMENSION_HEIGHT_mm = 2.0
TITLE_HEIGHT_mm = 3.5
TITLE_WIDTH_mm = 150.0  # a longer title wraps (paper mm at TITLE_HEIGHT_mm)
TEXT_GAP_mm = 0.5  # dimension figure off its line
TICK_mm = 1.0  # half length of a dimension's end tick (paper)
_DECIMALS = 2  # paper mm in the stored scene


def text_width_mm(text: str, height_mm: float) -> float:
    """Width on paper of `text` at `height_mm` (the font size), in the PDF font."""
    register_fonts()
    return float(stringWidth(text, SANS, height_mm))


def text_ascent_descent_mm(height_mm: float) -> tuple[float, float]:
    """The PDF font's ascent above and descent below the baseline at `height_mm`, both
    positive: a viewer places the baseline by them and never measures text."""
    register_fonts()
    ascent, descent = getAscentDescent(SANS, height_mm)
    return float(ascent), float(-descent)


@dataclass(frozen=True)
class Polyline:
    id: str
    layer: Layer
    points: tuple[Point, ...]
    closed: bool = False
    dashed: bool = False  # top bars in plan (black-and-white safe)
    solid: bool = False  # filled black (scale bar segments, 6.5b)
    type: str = "polyline"


@dataclass(frozen=True)
class Circle:
    id: str
    layer: Layer
    centre: Point
    radius_mm: float
    filled: bool = True
    type: str = "circle"


@dataclass(frozen=True)
class Text:
    """`at` is the anchor point on the text's baseline."""

    id: str
    text: str
    at: Point
    height_mm: float = LABEL_HEIGHT_mm
    anchor: Anchor = "start"
    angle_deg: float = 0.0
    layer: Layer = "text"
    type: str = "text"
    clash: bool = False  # placed where it clashes: no clear place was found (highlighted)
    moved: bool = False  # moved by the engineer (6.4b)

    @property
    def width_mm(self) -> float:
        return text_width_mm(self.text, self.height_mm)

    def box(self) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) of an unrotated text, baseline to cap height."""
        shift = {"start": 0.0, "middle": 0.5, "end": 1.0}[self.anchor] * self.width_mm
        x0 = self.at[0] - shift
        return x0, self.at[1], x0 + self.width_mm, self.at[1] + self.height_mm


@dataclass(frozen=True)
class Dimension:
    """A linear dimension from `start` to `end` with its line `offset_mm` to the left of
    start → end, and `text` the figured value."""

    id: str
    start: Point
    end: Point
    offset_mm: float
    text: str
    height_mm: float = DIMENSION_HEIGHT_mm
    layer: Layer = "dimension"
    type: str = "dimension"
    along_mm: float = 0.0  # figure shifted along the line by the engineer (6.4b)
    moved: bool = False
    clash: bool = False  # the moved figure clashes (highlighted)

    def line(self) -> Segment:
        """The dimension line (start and end moved `offset_mm` to the left)."""
        nx, ny = _left(self.start, self.end)
        o = self.offset_mm
        return (
            (self.start[0] + nx * o, self.start[1] + ny * o),
            (self.end[0] + nx * o, self.end[1] + ny * o),
        )

    def text_centre(self) -> Point:
        """Centre of the figured text: over the middle of the line, on its left side, read
        along it (every renderer places it here)."""
        (a, b), (nx, ny) = self.line(), _left(self.start, self.end)
        gap, (ux, uy) = TEXT_GAP_mm + self.height_mm / 2, (ny, -nx)  # unit along start → end
        x, y = (a[0] + b[0]) / 2 + nx * gap, (a[1] + b[1]) / 2 + ny * gap
        return x + ux * self.along_mm, y + uy * self.along_mm

    def text_angle_deg(self) -> float:
        """Angle of the figured text, anticlockwise from paper x, turned to read in (-90, 90]."""
        (a, b) = self.line()
        angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        if angle <= -90.0:
            angle += 180.0
        elif angle > 90.0:
            angle -= 180.0
        return angle

    def ticks(self) -> tuple[Segment, Segment]:
        """A short tick square to the line across each end of it."""
        (a, b) = self.line()
        length = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        tx, ty = (b[1] - a[1]) / length * TICK_mm, -(b[0] - a[0]) / length * TICK_mm
        return (
            ((a[0] - tx, a[1] - ty), (a[0] + tx, a[1] + ty)),
            ((b[0] - tx, b[1] - ty), (b[0] + tx, b[1] + ty)),
        )

    def text_box(self) -> Box:
        """The figured text's extent (turned with the line)."""
        cx, cy = self.text_centre()
        dx, dy = self.end[0] - self.start[0], self.end[1] - self.start[1]
        length = math.hypot(dx, dy) or 1.0
        c, s = abs(dx / length), abs(dy / length)
        w, h = text_width_mm(self.text, self.height_mm), self.height_mm
        half_x, half_y = (w * c + h * s) / 2, (w * s + h * c) / 2
        return cx - half_x, cy - half_y, cx + half_x, cy + half_y


@dataclass(frozen=True)
class Leader:
    """From a label (`points[0]`) to what it names (`points[-1]`)."""

    id: str
    points: tuple[Point, ...]
    layer: Layer = "leader"
    type: str = "leader"


Item = Polyline | Circle | Text | Dimension | Leader


@dataclass(frozen=True)
class View:
    id: str
    title: str
    scale: int  # 1:scale
    items: tuple[Item, ...]
    # Where a view too long for a sheet may be cut (paper mm along `cut_axis`, 6.5b): column
    # elevations at mid-storey ("y"), beam elevations at mid-span ("x").
    cut_axis: Literal["x", "y"] | None = None
    cuts: tuple[float, ...] = ()

    def texts(self) -> list[Text]:
        return [i for i in self.items if isinstance(i, Text)]

    def bounds(self) -> Box:
        """(x0, y0, x1, y1) of everything the view draws, turned texts included (a viewer
        places views on the sheet by it)."""
        points: list[Point] = []
        for item in self.items:
            points += [p for segment in segments(item) for p in segment]
            if isinstance(item, Dimension):
                points += [p for tick in item.ticks() for p in tick]
            for x0, y0, x1, y1 in boxes(item):
                corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                if isinstance(item, Text) and item.angle_deg:
                    corners = [_turned(c, item.at, item.angle_deg) for c in corners]
                points += corners
        if not points:
            return 0.0, 0.0, 0.0, 0.0
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return min(xs), min(ys), max(xs), max(ys)


DrawingKind = Literal["beam", "slab", "column", "foundation"]


@dataclass(frozen=True)
class DrawingHead:
    """What a drawing list shows, known before the drawing is laid out (spec 26 step 2)."""

    id: str
    kind: DrawingKind
    title: str
    members: tuple[str, ...]
    out_of_date: bool
    provisional_marks: bool
    reason: str = ""  # why it cannot be drawn ("B5 has no stored design: ..."), else ""


class DrawingBuilder(Protocol):
    """One group's drawing: `head()` is cheap, `drawing(scales)` lays it out with any view at a
    chosen scale (the others at their default; unit 6.5a). Each call starts afresh."""

    def head(self) -> DrawingHead: ...

    def drawing(self, scales: Mapping[str, int] = ...) -> "Drawing": ...


@dataclass(frozen=True)
class Refused:
    """A drawing that includes a member it cannot draw yet: listed, never laid out."""

    refused_head: DrawingHead

    def head(self) -> DrawingHead:
        return self.refused_head

    def drawing(self, scales: Mapping[str, int] | None = None) -> "Drawing":
        raise DesignInputError(self.refused_head.reason)


@dataclass(frozen=True)
class Drawing:
    id: str  # "beam:B1+B2": the group's first member, stable across re-designs
    kind: DrawingKind
    title: str  # "B1+B2, B13+B14, B25+B26 (L1–L3)"
    title_lines: tuple[str, ...]  # the title wrapped to the sheet's title width
    members: tuple[str, ...]  # every line or element the drawing stands for
    views: tuple[View, ...]
    notes: tuple[str, ...]
    out_of_date: bool = False
    provisional_marks: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)
    bar_key: tuple[tuple[str, str], ...] = ()  # mark-only label -> full label, on the sheet

    @staticmethod
    def of(
        head: DrawingHead,
        views: tuple[View, ...],
        notes: tuple[str, ...],
        warnings: tuple[str, ...],
        bar_key: tuple[tuple[str, str], ...] = (),
    ) -> "Drawing":
        return Drawing(
            head.id, head.kind, head.title, wrap(head.title, TITLE_HEIGHT_mm, TITLE_WIDTH_mm),
            head.members, views, notes, head.out_of_date, head.provisional_marks, warnings,
            bar_key,
        )  # fmt: skip

    def view(self, view_id: str) -> View:
        return next(v for v in self.views if v.id == view_id)

    def to_json(self) -> dict[str, object]:
        """Plain JSON with paper lengths rounded (snapshots, API)."""
        data: object = _rounded(asdict(self))
        assert isinstance(data, dict)
        return data


_UNSET: dict[str, object] = {
    "clash": False, "moved": False, "along_mm": 0.0, "solid": False, "cut_axis": None, "cuts": (),
}  # fmt: skip


def _rounded(value: object) -> object:
    if isinstance(value, float):
        return round(value, _DECIMALS) + 0.0  # no "-0.0"
    if isinstance(value, dict):
        return {  # flags and shifts only where they are set
            k: _rounded(v) for k, v in value.items() if not (k in _UNSET and v == _UNSET[k])
        }
    if isinstance(value, list | tuple):
        return [_rounded(v) for v in value]
    return value


def overlaps(one: Sequence[float], other: Sequence[float], gap_mm: float = 0.0) -> bool:
    """Whether two (x0, y0, x1, y1) boxes overlap, `gap_mm` apart counting as touching."""
    return not (
        one[2] + gap_mm <= other[0]
        or other[2] + gap_mm <= one[0]
        or one[3] + gap_mm <= other[1]
        or other[3] + gap_mm <= one[1]
    )


def _left(start: Point, end: Point) -> Point:
    length = math.hypot(end[0] - start[0], end[1] - start[1]) or 1.0
    return -(end[1] - start[1]) / length, (end[0] - start[0]) / length


def segments(item: Item) -> list[Segment]:
    """The straight pieces an item draws (texts and circles have none)."""
    if isinstance(item, Polyline | Leader):
        points = list(item.points)
        if isinstance(item, Polyline) and item.closed:
            points.append(points[0])
        return list(itertools.pairwise(points))
    if isinstance(item, Dimension):
        return [item.line()]
    return []


def boxes(item: Item) -> list[Box]:
    """The areas an item's texts and filled marks take (lines have none)."""
    if isinstance(item, Text):
        return [item.box()]
    if isinstance(item, Dimension):
        return [item.text_box()]
    if isinstance(item, Circle):
        (x, y), r = item.centre, item.radius_mm
        return [(x - r, y - r, x + r, y + r)]
    return []


def _turned(p: Point, about: Point, angle_deg: float) -> Point:
    a = math.radians(angle_deg)
    dx, dy = p[0] - about[0], p[1] - about[1]
    c, s = math.cos(a), math.sin(a)
    return about[0] + dx * c - dy * s, about[1] + dx * s + dy * c


def segment_hits_box(segment: Segment, box: Box) -> bool:
    """Whether a straight piece crosses or lies in a box (Liang–Barsky clipping)."""
    (x0, y0), (x1, y1) = segment
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - box[0]), (dx, box[2] - x0), (-dy, y0 - box[1]), (dy, box[3] - y0)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return False
    return True


def clashes(view: View, gap_mm: float = 0.0) -> list[tuple[str, str]]:
    """Every text (labels, tags, dimension figures, bubbles) that overlaps another text or
    mark, or that a line crosses, apart from its own leader, dimension line or bubble."""
    found: list[tuple[str, str]] = []
    marks = [(i.id, b) for i in view.items for b in boxes(i)]
    lines = [(i.id, s) for i in view.items for s in segments(i)]
    for n, (a, box) in enumerate(marks):
        for b, other in marks[n + 1 :]:
            if _owned(a, b) or _owned(b, a):
                continue
            if overlaps(box, other, gap_mm) and (_text(a) or _text(b)):
                found.append((a, b))
        if not _text(a):
            continue
        for b, s in lines:
            if not _owned(a, b) and segment_hits_box(s, box):
                found.append((a, b))
    return found


def _text(item_id: str) -> bool:
    return not item_id.split(":")[0].endswith(("bar", "bubble")) and ":bar:" not in item_id


def _owned(text_id: str, other_id: str) -> bool:
    """The leader of a label or tag, the line of a dimension, the bubble of a grid label."""
    if text_id == other_id:
        return True
    own = text_id.replace("label:", "leader:", 1) if "label:" in text_id else f"leader:{text_id}"
    bubble = text_id.replace("grid-label:", "grid-bubble:", 1)
    return other_id in (own, bubble)


def break_line(start: Point, end: Point, size_mm: float = 1.2) -> tuple[Point, ...]:
    """A straight line from `start` to `end` with a zig-zag in its middle: drawing practice for
    a member drawn cut short (6.5b, founder). `size_mm` is the zig's height either side (paper)."""
    (ax, ay), (bx, by) = start, end
    length = math.hypot(bx - ax, by - ay)
    if length == 0:
        return (start, end)
    ux, uy = (bx - ax) / length, (by - ay) / length
    nx, ny = -uy, ux
    mx, my = (ax + bx) / 2, (ay + by) / 2
    h = min(size_mm, length / 4)
    return (
        start,
        (mx - ux * h / 2, my - uy * h / 2),
        (mx - ux * h / 6 + nx * h, my - uy * h / 6 + ny * h),
        (mx + ux * h / 6 - nx * h, my + uy * h / 6 - ny * h),
        (mx + ux * h / 2, my + uy * h / 2),
        end,
    )


def wrap(text: str, height_mm: float, width_mm: float) -> tuple[str, ...]:
    """`text` in lines no wider than `width_mm`, broken after ", " (a single item wider than
    the width keeps a line of its own)."""
    lines: list[str] = []
    for piece in text.split(", "):
        joined = f"{lines[-1]}, {piece}" if lines else piece
        if lines and text_width_mm(joined + ",", height_mm) <= width_mm:
            lines[-1] = joined
        else:
            if lines:
                lines[-1] += ","
            lines.append(piece)
    return tuple(lines)
