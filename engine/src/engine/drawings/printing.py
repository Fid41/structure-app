"""Member drawings ready to print (spec 26 step 3, unit 6.5c-1): each chosen drawing as shown
in the viewer (its view scales, label and dimension moves, notes and title fields) laid out on
sheets. One refusal lists every drawing that cannot be printed and why: a drawing the engine
cannot draw yet, an out-of-date drawing marked FOR CONSTRUCTION (founder), a view that does not
fit the paper (with what would)."""

from collections.abc import Sequence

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
    catalog: DrawingCatalog, project: Project, drawing_id: str
) -> tuple[Drawing, DrawingEdit | None, dict[str, int]]:
    """The drawing as the viewer shows it: at its chosen view scales with the engineer's edits
    applied; with its edit and each view's default scale."""
    head = catalog.head(drawing_id)
    base = catalog.drawing(drawing_id)
    edit, inherited_from = effective_edit(project, head)
    defaults = {v.id: v.scale for v in base.views}
    drawing = catalog.drawing(drawing_id, chosen_scales(edit))
    return edited(drawing, edit, inherited_from, defaults), edit, defaults


def print_sheets(
    catalog: DrawingCatalog, project: Project, drawing_ids: Sequence[str], paper: Paper
) -> list[tuple[Drawing, Sheet]]:
    """Every page of the chosen drawings, in order; refuses with every reason at once."""
    reasons: list[str] = []
    pages: list[tuple[Drawing, Sheet]] = []
    for drawing_id in drawing_ids:
        head = catalog.head(drawing_id)
        if head.reason:
            reasons.append(f"{head.title}: {head.reason}")
            continue
        drawing, edit, _ = shown(catalog, project, drawing_id)
        title = sheet_title(project, drawing, edit, catalog.default_number(drawing_id))
        if title.status == "FOR CONSTRUCTION" and drawing.out_of_date:
            reasons.append(
                f"{drawing.title}: out of date, so it cannot be printed FOR CONSTRUCTION "
                "(re-run Design, or set its status to PRELIMINARY or FOR APPROVAL)"
            )
            continue
        notes = [n.text for n in edit.notes] if edit else []
        try:
            sheets = lay_out(drawing, title, paper, notes, _rescaled(catalog, drawing))
        except SheetLayoutError as error:
            reasons.append(str(error))
            continue
        pages += [(drawing, s) for s in sheets]
    if reasons:
        raise PrintRefusedError("Cannot print: " + "; ".join(reasons))
    return pages


def _rescaled(catalog: DrawingCatalog, drawing: Drawing) -> Rescaled:
    shown_scales = {v.id: v.scale for v in drawing.views}

    def other(view: View) -> list[View]:
        return [
            catalog.drawing(drawing.id, {**shown_scales, view.id: s}).view(view.id)
            for s in allowed_scales(drawing.kind, view.id)
            if s != view.scale
        ]

    return other
