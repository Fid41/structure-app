"""Member drawing schemas (spec 26 step 2, unit 6.4a): the drawing scene in paper mm (y up), as
the engine lays it out. Dimensions carry their line, end ticks and text position and angle, so
a viewer only scales paper mm to the screen."""

from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.drawings.scales import allowed_scales
from engine.drawings.scene import (
    Anchor,
    Circle,
    Dimension,
    Drawing,
    DrawingHead,
    DrawingKind,
    Item,
    Layer,
    Leader,
    Point,
    Polyline,
    Text,
    View,
    text_ascent_descent_mm,
    text_width_mm,
)
from engine.drawings.sheet import Paper
from engine.model.drawing_edits import (
    DimensionMove,
    DrawingEdit,
    DrawingStatus,
    LabelMove,
    TitleBlock,
    TitleOverrides,
)

_DECIMALS = 2  # paper mm


def _r(value: float) -> float:
    return round(value, _DECIMALS) + 0.0  # no "-0.0"


def _p(point: Point) -> tuple[float, float]:
    return _r(point[0]), _r(point[1])


class PolylineOut(BaseModel):
    type: Literal["polyline"] = "polyline"
    id: str
    layer: Layer
    points: list[tuple[float, float]]
    closed: bool
    dashed: bool


class CircleOut(BaseModel):
    type: Literal["circle"] = "circle"
    id: str
    layer: Layer
    centre: tuple[float, float]
    radius_mm: float
    filled: bool


class TextOut(BaseModel):
    type: Literal["text"] = "text"
    id: str
    layer: Layer
    text: str
    at: tuple[float, float]  # the baseline point at `anchor`
    height_mm: float
    anchor: Anchor
    angle_deg: float  # anticlockwise from paper x
    width_mm: float  # in the PDF font: a viewer aligns by it and never measures text
    ascent_mm: float  # the PDF font's ascent above the baseline at height_mm
    descent_mm: float  # and its descent below it (positive)
    clash: bool  # a label with no clear place, put at its bar where it clashes: highlight it
    moved: bool  # moved by the engineer (6.4b)


class DimensionOut(BaseModel):
    type: Literal["dimension"] = "dimension"
    id: str
    layer: Layer
    text: str
    height_mm: float
    line: list[tuple[float, float]]  # the dimension line, two points
    ticks: list[list[tuple[float, float]]]  # one short segment across each end
    text_at: tuple[float, float]  # centre of the figured text
    text_angle_deg: float  # anticlockwise from paper x, readable
    text_width_mm: float
    text_ascent_mm: float
    text_descent_mm: float
    moved: bool  # line or figure moved by the engineer (6.4b); the value never changes
    clash: bool  # the moved figure clashes: highlight it


class LeaderOut(BaseModel):
    type: Literal["leader"] = "leader"
    id: str
    layer: Layer
    points: list[tuple[float, float]]  # from the label to what it names (the last point)


ItemOut = Annotated[
    PolylineOut | CircleOut | TextOut | DimensionOut | LeaderOut, Field(discriminator="type")
]


class ViewOut(BaseModel):
    id: str
    title: str
    scale: int  # 1:scale
    allowed_scales: list[int]  # the scales this view may be set to (6.5a)
    default_scale: int
    bounds: tuple[float, float, float, float]  # x0, y0, x1, y1 of what it draws
    items: list[ItemOut]


class BarKeyOut(BaseModel):
    label: str  # as printed: the mark only, e.g. "S07 T1"
    full: str  # "20Y12-S07-200 T1"


class DrawingHeadOut(BaseModel):
    id: str  # "beam:B1+B2": stable across re-designs
    kind: DrawingKind
    title: str
    members: list[str]
    out_of_date: bool
    provisional_marks: bool
    reason: str  # why it cannot be drawn yet (opening it gives this as a 422), else ""

    @staticmethod
    def of(head: DrawingHead) -> "DrawingHeadOut":
        return DrawingHeadOut(
            id=head.id,
            kind=head.kind,
            title=head.title,
            members=list(head.members),
            out_of_date=head.out_of_date,
            provisional_marks=head.provisional_marks,
            reason=head.reason,
        )


class DrawingListOut(BaseModel):
    code_label: str
    drawings: list[DrawingHeadOut]


class NoteOut(BaseModel):
    id: str
    text: str


class TitleOut(BaseModel):
    """The drawing's title block: per-drawing fields (engineer's or generated; `edited` names
    those the engineer set) and the project's block."""

    title: str
    number: str
    revision: str
    date: str
    status: DrawingStatus
    edited: list[str]
    company: str
    drawn_by: str
    checked_by: str


class DrawingOut(DrawingHeadOut):
    title_lines: list[str]
    views: list[ViewOut]
    notes: list[str]  # generated, read-only
    engineer_notes: list[NoteOut]
    warnings: list[str]
    bar_key: list[BarKeyOut]
    label_moves: list[LabelMove]  # the stored offsets the UI adds a drag to
    dimension_moves: list[DimensionMove]
    title_block: TitleOut

    @staticmethod
    def of_drawing(
        drawing: Drawing,
        edit: DrawingEdit | None = None,
        block: TitleBlock | None = None,
        defaults: Mapping[str, int] | None = None,  # each view's default scale
        number: str = "",  # the default drawing number (S-B-01)
    ) -> "DrawingOut":
        head = DrawingHeadOut.of(
            DrawingHead(
                drawing.id, drawing.kind, drawing.title, drawing.members,
                drawing.out_of_date, drawing.provisional_marks,
            )
        )  # fmt: skip
        return DrawingOut(
            **head.model_dump(),
            title_lines=list(drawing.title_lines),
            views=[_view(v, drawing.kind, defaults or {}) for v in drawing.views],
            notes=list(drawing.notes),
            engineer_notes=[NoteOut(id=n.id, text=n.text) for n in edit.notes] if edit else [],
            warnings=list(drawing.warnings),
            bar_key=[BarKeyOut(label=k, full=v) for k, v in drawing.bar_key],
            label_moves=list(edit.labels) if edit else [],
            dimension_moves=list(edit.dimensions) if edit else [],
            title_block=_title(
                drawing, edit.title if edit else TitleOverrides(), block or TitleBlock(), number
            ),
        )


def _title(
    drawing: Drawing, title: TitleOverrides, block: TitleBlock, number: str = ""
) -> TitleOut:
    given = title.model_dump(exclude_none=True)
    generated = {
        "title": drawing.title, "number": number, "revision": "", "date": "",
        "status": "PRELIMINARY",
    }  # fmt: skip
    return TitleOut(**{**generated, **given}, edited=sorted(given), **block.model_dump())


def _view(view: View, kind: DrawingKind, defaults: Mapping[str, int]) -> ViewOut:
    x0, y0, x1, y1 = view.bounds()
    default = defaults.get(view.id, view.scale)
    offered = sorted({*allowed_scales(kind, view.id), default})
    return ViewOut(
        id=view.id, title=view.title, scale=view.scale, allowed_scales=offered,
        default_scale=default,
        bounds=(_r(x0), _r(y0), _r(x1), _r(y1)),
        items=[_item(i) for i in view.items],
    )  # fmt: skip


def _item(item: Item) -> PolylineOut | CircleOut | TextOut | DimensionOut | LeaderOut:
    if isinstance(item, Polyline):
        return PolylineOut(
            id=item.id, layer=item.layer, points=[_p(q) for q in item.points],
            closed=item.closed, dashed=item.dashed,
        )  # fmt: skip
    if isinstance(item, Circle):
        return CircleOut(
            id=item.id, layer=item.layer, centre=_p(item.centre), radius_mm=_r(item.radius_mm),
            filled=item.filled,
        )  # fmt: skip
    if isinstance(item, Text):
        ascent, descent = text_ascent_descent_mm(item.height_mm)
        return TextOut(
            id=item.id, layer=item.layer, text=item.text, at=_p(item.at),
            height_mm=item.height_mm, anchor=item.anchor, angle_deg=_r(item.angle_deg),
            width_mm=_r(item.width_mm), ascent_mm=_r(ascent), descent_mm=_r(descent),
            clash=item.clash, moved=item.moved,
        )  # fmt: skip
    if isinstance(item, Dimension):
        ascent, descent = text_ascent_descent_mm(item.height_mm)
        return DimensionOut(
            id=item.id, layer=item.layer, text=item.text, height_mm=item.height_mm,
            line=[_p(q) for q in item.line()],
            ticks=[[_p(q) for q in tick] for tick in item.ticks()],
            text_at=_p(item.text_centre()), text_angle_deg=_r(item.text_angle_deg()),
            text_width_mm=_r(text_width_mm(item.text, item.height_mm)),
            text_ascent_mm=_r(ascent), text_descent_mm=_r(descent), moved=item.moved,
            clash=item.clash,
        )  # fmt: skip
    assert isinstance(item, Leader)
    return LeaderOut(id=item.id, layer=item.layer, points=[_p(q) for q in item.points])


class DrawingsPdfRequest(BaseModel):
    """Drawings to print, in order, on one paper size (6.5c-1)."""

    model_config = ConfigDict(extra="forbid")

    drawing_ids: list[str] = Field(min_length=1)
    paper: Paper = "A3"


class DrawingsZipRequest(BaseModel):
    """Drawings to export as one DXF each in a .zip, in order (6.6)."""

    model_config = ConfigDict(extra="forbid")

    drawing_ids: list[str] = Field(min_length=1)


class PrintCheckRow(BaseModel):
    """One drawing's print check (6.5c-2): printable, or the reason the print would give."""

    drawing_id: str
    title: str
    printable: bool
    reason: str | None
    sheets: int
    clashes: int  # labels and figures shown red on screen (not printed red)


class PrintCheckOut(BaseModel):
    paper: Paper
    drawings: list[PrintCheckRow]
