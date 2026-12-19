"""Drawing scene (spec 26): vector primitives in paper mm, grouped into views.

A view's items are drawn at its own scale (1:`scale`) with y up and the view's origin at
model (0, 0); the sheet layout places views (spec 26 steps 2 and 3). Every primitive has a
stable semantic id ("label:supportB:top:1", never a list position), so a drawing edit keyed
by it survives a re-design. Text widths come from the PDF's own font metrics, so the editor
and the PDF agree on where labels sit.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Literal

from reportlab.pdfbase.pdfmetrics import stringWidth

from engine.reports.fonts import SANS, register_fonts

Point = tuple[float, float]
Layer = Literal["concrete", "outline", "grid", "bar", "link", "dimension", "leader", "text"]
Anchor = Literal["start", "middle", "end"]
LABEL_HEIGHT_mm = 2.5  # paper mm (drafting practice)
DIMENSION_HEIGHT_mm = 2.0
TITLE_HEIGHT_mm = 3.5
_DECIMALS = 2  # paper mm in the stored scene


def text_width_mm(text: str, height_mm: float) -> float:
    """Width on paper of `text` at `height_mm` (the font size), in the PDF font."""
    register_fonts()
    return float(stringWidth(text, SANS, height_mm))


@dataclass(frozen=True)
class Polyline:
    id: str
    layer: Layer
    points: tuple[Point, ...]
    closed: bool = False
    dashed: bool = False  # top bars in plan (black-and-white safe)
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

    def texts(self) -> list[Text]:
        return [i for i in self.items if isinstance(i, Text)]


@dataclass(frozen=True)
class Drawing:
    id: str  # "beam:B1+B2": the group's first member, stable across re-designs
    kind: Literal["beam", "slab", "column", "foundation"]
    title: str  # "B1+B2, B13+B14, B25+B26 (L1–L3)"
    title_lines: tuple[str, ...]  # the title wrapped to the sheet's title width
    members: tuple[str, ...]  # every line or element the drawing stands for
    views: tuple[View, ...]
    notes: tuple[str, ...]
    out_of_date: bool = False
    provisional_marks: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def view(self, view_id: str) -> View:
        return next(v for v in self.views if v.id == view_id)

    def to_json(self) -> dict[str, object]:
        """Plain JSON with paper lengths rounded (snapshots, API)."""
        data: object = _rounded(asdict(self))
        assert isinstance(data, dict)
        return data


def _rounded(value: object) -> object:
    if isinstance(value, float):
        return round(value, _DECIMALS) + 0.0  # no "-0.0"
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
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
