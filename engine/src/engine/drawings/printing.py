"""Member drawings ready to print (spec 26 step 3, unit 6.5c-1): each chosen drawing as shown
in the viewer (its view scales, label and dimension moves, notes and title fields) laid out on
sheets. One refusal lists every drawing that cannot be printed and why: a drawing the engine
cannot draw yet, an out-of-date drawing marked FOR CONSTRUCTION (founder), a view that does not
fit the paper (with what would)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from engine.design.errors import DesignInputError
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.edits import edited, effective_edit
from engine.drawings.scales import allowed_scales
from engine.drawings.scene import Drawing, View
from engine.drawings.sheet import Paper, Rescaled, Sheet, SheetLayoutError, lay_out, sheet_title
from engine.model.drawing_edits import DrawingEdit
from engine.model.project import Project


class PrintRefusedError(DesignInputError):
    """Some chosen drawings cannot be printed (the message lists each with its reason)."""


def chosen_scales(edit: DrawingEdit | None) -> dict[str, int]:
    return {v.view_id: v.scale for v in edit.scales} if edit else {}


def shown(
    catalog: DrawingCatalog,
    project: Project,
    drawing_id: str,
    scales: Mapping[str, int] | None = None,
) -> tuple[Drawing, DrawingEdit | None, dict[str, int]]:
    """The drawing as the viewer shows it: at its chosen view scales (or laid out again at
    `scales`) with the engineer's edits applied; with its edit and each view's default scale."""
    head = catalog.head(drawing_id)
    base = catalog.drawing(drawing_id)
    edit, inherited_from = effective_edit(project, head)
    defaults = {v.id: v.scale for v in base.views}
    drawing = catalog.drawing(drawing_id, chosen_scales(edit) if scales is None else scales)
    return edited(drawing, edit, inherited_from, defaults), edit, defaults


@dataclass(frozen=True)
class PrintCheck:
    """One drawing laid out for print: its pages, or why it cannot be printed."""

    drawing_id: str
    title: str
    reason: str | None
    pages: tuple[tuple[Drawing, Sheet], ...] = ()
    clashes: int = 0  # labels and figures placed where they clash (red on screen only)


def check_print(
    catalog: DrawingCatalog, project: Project, drawing_id: str, paper: Paper
) -> PrintCheck:
    """The one layout and refusal rule of printing (the print-check dry run and the print)."""
    head = catalog.head(drawing_id)
    if head.reason:
        return PrintCheck(drawing_id, head.title, f"{head.title}: {head.reason}")
    drawing, edit, _ = shown(catalog, project, drawing_id)
    title = sheet_title(project, drawing, edit, catalog.default_number(drawing_id))
    if title.status == "FOR CONSTRUCTION" and drawing.out_of_date:
        return PrintCheck(
            drawing_id,
            drawing.title,
            f"{drawing.title}: out of date, so it cannot be printed FOR CONSTRUCTION "
            "(re-run Design, or set its status to PRELIMINARY or FOR APPROVAL)",
        )
    notes = [n.text for n in edit.notes] if edit else []
    try:
        sheets = lay_out(drawing, title, paper, notes, _rescaled(catalog, drawing))
    except SheetLayoutError as error:
        return PrintCheck(drawing_id, drawing.title, str(error))
    clashes = sum(
        1 for view in drawing.views for item in view.items if getattr(item, "clash", False)
    )
    return PrintCheck(drawing_id, drawing.title, None, tuple((drawing, s) for s in sheets), clashes)


def print_sheets(
    catalog: DrawingCatalog, project: Project, drawing_ids: Sequence[str], paper: Paper
) -> list[tuple[Drawing, Sheet]]:
    """Every page of the chosen drawings, in order; refuses with every reason at once."""
    checks = [check_print(catalog, project, d, paper) for d in drawing_ids]
    reasons = [c.reason for c in checks if c.reason is not None]
    if reasons:
        raise PrintRefusedError("Cannot print: " + "; ".join(reasons))
    return [page for c in checks for page in c.pages]


def _rescaled(catalog: DrawingCatalog, drawing: Drawing) -> Rescaled:
    shown_scales = {v.id: v.scale for v in drawing.views}

    def other(view: View) -> list[View]:
        return [
            catalog.drawing(drawing.id, {**shown_scales, view.id: s}).view(view.id)
            for s in allowed_scales(drawing.kind, view.id)
            if s != view.scale
        ]

    return other
