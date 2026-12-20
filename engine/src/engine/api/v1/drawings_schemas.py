"""Member drawing schemas (spec 26 step 2, unit 6.4a): the drawing scene in paper mm (y up), as
the engine lays it out. Dimensions carry their line, end ticks and text position and angle, so
a viewer only scales paper mm to the screen."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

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

    @staticmethod
    def of(head: DrawingHead) -> "DrawingHeadOut":
        return DrawingHeadOut(
            id=head.id,
            kind=head.kind,
            title=head.title,
            members=list(head.members),
            out_of_date=head.out_of_date,
            provisional_marks=head.provisional_marks,
        )


class DrawingListOut(BaseModel):
    code_label: str
    drawings: list[DrawingHeadOut]


class DrawingOut(DrawingHeadOut):
    title_lines: list[str]
    views: list[ViewOut]
    notes: list[str]
    warnings: list[str]
    bar_key: list[BarKeyOut]

    @staticmethod
    def of_drawing(drawing: Drawing) -> "DrawingOut":
        head = DrawingHeadOut.of(
            DrawingHead(
                drawing.id, drawing.kind, drawing.title, drawing.members,
                drawing.out_of_date, drawing.provisional_marks,
            )
        )  # fmt: skip
        return DrawingOut(
            **head.model_dump(),
            title_lines=list(drawing.title_lines),
            views=[_view(v) for v in drawing.views],
            notes=list(drawing.notes),
            warnings=list(drawing.warnings),
            bar_key=[BarKeyOut(label=k, full=v) for k, v in drawing.bar_key],
        )


def _view(view: View) -> ViewOut:
    return ViewOut(
        id=view.id, title=view.title, scale=view.scale, items=[_item(i) for i in view.items]
    )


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
        return TextOut(
            id=item.id, layer=item.layer, text=item.text, at=_p(item.at),
            height_mm=item.height_mm, anchor=item.anchor, angle_deg=_r(item.angle_deg),
        )  # fmt: skip
    if isinstance(item, Dimension):
        return DimensionOut(
            id=item.id, layer=item.layer, text=item.text, height_mm=item.height_mm,
            line=[_p(q) for q in item.line()],
            ticks=[[_p(q) for q in tick] for tick in item.ticks()],
            text_at=_p(item.text_centre()), text_angle_deg=_r(item.text_angle_deg()),
        )  # fmt: skip
    assert isinstance(item, Leader)
    return LeaderOut(id=item.id, layer=item.layer, points=[_p(q) for q in item.points])
