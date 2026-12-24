"""The engineer's edits to member drawings and the project title block (spec 26 step 2, 6.4b).

Edits are keyed by drawing id ("beam:B1+B2") and each moved item by its semantic id, so they
survive a re-design. They are applied on top of the generated drawing: they never change a
design, mark nothing out of date and never rebuild the drawings. Dimensions move (line offset,
figure along the line); their value is never editable. Generated notes stay read-only; the
engineer adds notes of their own. Unit 6.5a: each view may be set to another scale; a move is
stored with the scale it was made at and applies only at that scale (founder: it returns if the
scale returns). A move without a scale was made before 6.5a, at the view's default scale.
"""

from typing import Literal, Self

from pydantic import PositiveInt, model_validator

from engine.model.base import Finite, Frozen, Id, Text


class LabelMove(Frozen):
    """A bar label moved `dx`, `dy` (paper mm) from where the engine placed it; its leader
    stays on the bar."""

    item_id: Text
    dx_mm: Finite
    dy_mm: Finite
    scale: PositiveInt | None = None  # 1:n the move was made at (None: the view's default)


class DimensionMove(Frozen):
    """A dimension line moved further out (`offset_mm`, paper mm) and its figure shifted
    along the line (`along_mm`)."""

    item_id: Text
    offset_mm: Finite = 0.0
    along_mm: Finite = 0.0
    scale: PositiveInt | None = None  # 1:n the move was made at (None: the view's default)


class ViewScale(Frozen):
    """A view drawn at another scale than its default (1:n)."""

    view_id: Text
    scale: PositiveInt


class DrawingNote(Frozen):
    id: Id
    text: Text


# Unit 6.5b (founder): printed in the title block; None = PRELIMINARY. An out-of-date drawing is
# never printed FOR CONSTRUCTION (6.5c refuses it).
DrawingStatus = Literal["PRELIMINARY", "FOR APPROVAL", "FOR CONSTRUCTION"]


class TitleOverrides(Frozen):
    """Per-drawing title block fields; None = the generated value."""

    title: Text | None = None
    number: Text | None = None
    revision: Text | None = None
    date: Text | None = None
    status: DrawingStatus | None = None


class DrawingEdit(Frozen):
    drawing_id: Id
    # The drawing's members when last edited: a drawing split off this group inherits the
    # moves whose items it still has.
    members: tuple[Text, ...] = ()
    labels: tuple[LabelMove, ...] = ()
    dimensions: tuple[DimensionMove, ...] = ()
    notes: tuple[DrawingNote, ...] = ()
    title: TitleOverrides = TitleOverrides()
    scales: tuple[ViewScale, ...] = ()

    @model_validator(mode="after")
    def _unique_items(self) -> Self:
        for what, ids in (
            ("label", [(m.item_id, m.scale) for m in self.labels]),
            ("dimension", [(m.item_id, m.scale) for m in self.dimensions]),
            ("note", [n.id for n in self.notes]),
            ("view scale", [v.view_id for v in self.scales]),
        ):
            if len(set(ids)) != len(ids):
                raise ValueError(f"{self.drawing_id}: a {what} is edited twice")
        return self

    def is_empty(self) -> bool:
        return not (self.labels or self.dimensions or self.notes or self.scales) and (
            self.title == TitleOverrides()
        )


class TitleBlock(Frozen):
    """One title block per project (company and names); not part of any design."""

    company: Text = ""
    drawn_by: Text = ""
    checked_by: Text = ""
