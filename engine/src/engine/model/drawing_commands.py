"""Commands on the engineer's drawing edits and the title block (spec 26 step 2, 6.4b).

Pure: project in, `Applied` out; each is one undo step and marks nothing out of date (drawing
edits are in no input hash). `members` is the drawing's group when the edit is made and `base`
the edit it inherits from a group it was split off, if any (both from the drawing catalog).
A move is stored as the total offset from where the engine places the item, so a second move
replaces the first.
"""

from collections.abc import Callable, Sequence

from engine.model.commands import Applied, CommandError, UnknownIdError, next_id
from engine.model.drawing_edits import (
    DimensionMove,
    DrawingEdit,
    DrawingNote,
    LabelMove,
    TitleBlock,
    TitleOverrides,
)
from engine.model.project import Project


def _changed(
    project: Project,
    drawing_id: str,
    members: Sequence[str],
    base: DrawingEdit | None,
    change: Callable[[DrawingEdit], DrawingEdit],
) -> Project:
    edits = {e.drawing_id: e for e in project.drawing_edits}
    start = edits.get(drawing_id) or base or DrawingEdit(drawing_id=drawing_id)
    start = start.model_copy(update={"drawing_id": drawing_id, "members": tuple(members)})
    new = change(start)
    kept = tuple(e for e in project.drawing_edits if e.drawing_id != drawing_id)
    return project.model_copy(update={"drawing_edits": kept if new.is_empty() else (*kept, new)})


def _short(drawing_id: str) -> str:
    return drawing_id.split(":", 1)[-1]


def move_label(
    project: Project,
    drawing_id: str,
    members: Sequence[str],
    base: DrawingEdit | None,
    item_id: str,
    dx_mm: float,
    dy_mm: float,
) -> Applied:
    def change(e: DrawingEdit) -> DrawingEdit:
        rest = tuple(m for m in e.labels if m.item_id != item_id)
        return e.model_copy(
            update={"labels": (*rest, LabelMove(item_id=item_id, dx_mm=dx_mm, dy_mm=dy_mm))}
        )

    return Applied(
        _changed(project, drawing_id, members, base, change), f"Move label on {_short(drawing_id)}"
    )


def move_dimension(
    project: Project,
    drawing_id: str,
    members: Sequence[str],
    base: DrawingEdit | None,
    item_id: str,
    offset_mm: float,
    along_mm: float,
) -> Applied:
    move = DimensionMove(item_id=item_id, offset_mm=offset_mm, along_mm=along_mm)

    def change(e: DrawingEdit) -> DrawingEdit:
        rest = tuple(m for m in e.dimensions if m.item_id != item_id)
        return e.model_copy(update={"dimensions": (*rest, move)})

    return Applied(
        _changed(project, drawing_id, members, base, change),
        f"Move dimension on {_short(drawing_id)}",
    )


def reset_item(
    project: Project,
    drawing_id: str,
    members: Sequence[str],
    base: DrawingEdit | None,
    item_id: str,
) -> Applied:
    """Put a moved label or dimension back where the engine places it."""

    def change(e: DrawingEdit) -> DrawingEdit:
        labels = tuple(m for m in e.labels if m.item_id != item_id)
        dims = tuple(m for m in e.dimensions if m.item_id != item_id)
        if len(labels) == len(e.labels) and len(dims) == len(e.dimensions):
            raise UnknownIdError(f"{item_id} is not moved on {drawing_id}")
        return e.model_copy(update={"labels": labels, "dimensions": dims})

    return Applied(
        _changed(project, drawing_id, members, base, change), f"Reset item on {_short(drawing_id)}"
    )


def add_note(
    project: Project, drawing_id: str, members: Sequence[str], base: DrawingEdit | None, text: str
) -> Applied:
    if not text.strip():
        raise CommandError("a note needs some text")
    edit = next((e for e in project.drawing_edits if e.drawing_id == drawing_id), None)
    note_id = next_id("N", (n.id for n in edit.notes) if edit else ())

    def change(e: DrawingEdit) -> DrawingEdit:
        return e.model_copy(update={"notes": (*e.notes, DrawingNote(id=note_id, text=text))})

    changed = _changed(project, drawing_id, members, base, change)
    return Applied(changed, f"Add note to {_short(drawing_id)}", (note_id,))


def edit_note(project: Project, drawing_id: str, note_id: str, text: str | None) -> Applied:
    """Change a note's text, or delete it (`text` None)."""
    edit = next((e for e in project.drawing_edits if e.drawing_id == drawing_id), None)
    if edit is None or all(n.id != note_id for n in edit.notes):
        raise UnknownIdError(f"no note {note_id} on {drawing_id}")
    if text is not None and not text.strip():
        raise CommandError("a note needs some text")

    def change(e: DrawingEdit) -> DrawingEdit:
        notes = (n.model_copy(update={"text": text}) if n.id == note_id else n for n in e.notes)
        kept = tuple(n for n in notes if text is not None or n.id != note_id)
        return e.model_copy(update={"notes": kept})

    what = "Edit note" if text is not None else "Delete note"
    changed = _changed(project, drawing_id, edit.members, None, change)
    return Applied(changed, f"{what} on {_short(drawing_id)}")


def set_title(
    project: Project,
    drawing_id: str,
    members: Sequence[str],
    base: DrawingEdit | None,
    fields: dict[str, str | None],
) -> Applied:
    """Per-drawing title block fields; only the fields given change (None = generated)."""

    def change(e: DrawingEdit) -> DrawingEdit:
        title = TitleOverrides.model_validate({**e.title.model_dump(), **fields})
        return e.model_copy(update={"title": title})

    return Applied(
        _changed(project, drawing_id, members, base, change), f"Edit title of {_short(drawing_id)}"
    )


def set_title_block(project: Project, fields: dict[str, str]) -> Applied:
    block = TitleBlock.model_validate({**project.title_block.model_dump(), **fields})
    return Applied(project.model_copy(update={"title_block": block}), "Edit title block")
