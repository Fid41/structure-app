"""Command bodies for the engineer's drawing edits and the title block (spec 26 step 2, 6.4b).
Moves are paper mm from where the engine places the item (the total, not a step)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Finite = Annotated[float, Field(allow_inf_nan=False)]
Text = Annotated[str, StringConstraints(max_length=200)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoveDrawingLabel(_Request):
    type: Literal["move_drawing_label"]
    drawing_id: str
    item_id: str
    dx_mm: Finite
    dy_mm: Finite


class MoveDrawingDimension(_Request):
    type: Literal["move_drawing_dimension"]
    drawing_id: str
    item_id: str
    offset_mm: Finite = 0.0  # the line moved further out (left of start → end)
    along_mm: Finite = 0.0  # the figure along the line


class ResetDrawingItem(_Request):
    type: Literal["reset_drawing_item"]
    drawing_id: str
    item_id: str


class AddDrawingNote(_Request):
    type: Literal["add_drawing_note"]
    drawing_id: str
    text: Text


class EditDrawingNote(_Request):
    type: Literal["edit_drawing_note"]
    drawing_id: str
    note_id: str
    text: Text


class DeleteDrawingNote(_Request):
    type: Literal["delete_drawing_note"]
    drawing_id: str
    note_id: str


class SetDrawingTitle(_Request):
    """Only the fields sent change; null puts back the generated value."""

    type: Literal["set_drawing_title"]
    drawing_id: str
    title: Text | None = None
    number: Text | None = None
    revision: Text | None = None
    date: Text | None = None


class SetTitleBlock(_Request):
    """Only the fields sent change."""

    type: Literal["set_title_block"]
    company: Text = ""
    drawn_by: Text = ""
    checked_by: Text = ""


DrawingCommand = (
    MoveDrawingLabel
    | MoveDrawingDimension
    | ResetDrawingItem
    | AddDrawingNote
    | EditDrawingNote
    | DeleteDrawingNote
    | SetDrawingTitle
    | SetTitleBlock
)
