"""Member drawing endpoints (spec 26 step 2, unit 6.4a): the list of drawings and one drawing's
scene, from the stored designs. The catalog is built in the request (the marks and bar runs
once, about 1 s for 4 storeys) and kept for the project's model revision and stored results;
a drawing is laid out when first opened. The engineer's drawing edits and the title block are
applied on top of the cached drawing (6.4b): editing them never rebuilds the catalog."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from engine.design.errors import DesignInputError
from engine.drawings.catalog import DrawingCatalog, UnknownDrawingError
from engine.drawings.edits import edited, effective_edit, is_label
from engine.drawings.scene import Dimension
from engine.model import commands as cmd
from engine.model import drawing_commands as draw
from engine.model.drawing_edits import DrawingEdit
from engine.model.project import Project, revalidated

from .commands_schemas import CommandResponse
from .drawing_edit_schemas import (
    AddDrawingNote,
    DeleteDrawingNote,
    DrawingCommand,
    EditDrawingNote,
    MoveDrawingDimension,
    MoveDrawingLabel,
    ResetDrawingItem,
    SetDrawingTitle,
    SetTitleBlock,
)
from .drawings_schemas import DrawingHeadOut, DrawingListOut, DrawingOut
from .grids_storeys import model_view
from .project import project_response, run_session_action, session_of

router = APIRouter()


def _catalog(request: Request) -> tuple[DrawingCatalog, Project]:
    session = session_of(request)

    def run() -> tuple[str, Project]:
        with session.lock:
            opened = session.current()
            return str(opened.path), opened.project

    path, project = run_session_action(run)
    try:  # built outside the session lock: autosave and edits go on meanwhile
        catalog = session.drawings.catalog(path, project)
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    return catalog, project


@router.get("/results/drawings")
def get_drawings(request: Request) -> DrawingListOut:
    catalog, project = _catalog(request)
    return DrawingListOut(
        code_label=project.settings.code_label(),
        drawings=[DrawingHeadOut.of(h) for h in catalog.heads],
    )


@router.get("/results/drawings/{drawing_id}")
def get_drawing(request: Request, drawing_id: str) -> DrawingOut:
    catalog, project = _catalog(request)
    try:
        base, head = catalog.drawing(drawing_id), catalog.head(drawing_id)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {drawing_id}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    edit, inherited_from = effective_edit(project, head)
    return DrawingOut.of_drawing(edited(base, edit, inherited_from), edit, project.title_block)


def run_drawing_command(body: DrawingCommand, request: Request) -> CommandResponse:
    """A drawing edit (one undo step, marks nothing out of date). The drawing and the moved
    item must exist; the drawing's members and any inherited edit come from the catalog."""
    members: tuple[str, ...] = ()
    base: DrawingEdit | None = None
    if not isinstance(body, SetTitleBlock):
        catalog, project = _catalog(request)
        try:
            head = catalog.head(body.drawing_id)
            base_drawing = catalog.drawing(body.drawing_id)
        except UnknownDrawingError as error:
            raise HTTPException(404, f"no drawing {body.drawing_id}") from error
        except DesignInputError as error:
            raise HTTPException(422, str(error)) from error
        members = head.members
        own, inherited_from = effective_edit(project, head)
        base = own if inherited_from else None
        if isinstance(body, MoveDrawingLabel | MoveDrawingDimension | ResetDrawingItem):
            items = {i.id: i for v in base_drawing.views for i in v.items}
            item = items.get(body.item_id)
            kind_ok = item is not None and (
                is_label(item) if isinstance(body, MoveDrawingLabel)
                else isinstance(item, Dimension) if isinstance(body, MoveDrawingDimension)
                else True
            )  # fmt: skip
            if not kind_ok and not isinstance(body, ResetDrawingItem):
                what = "label" if isinstance(body, MoveDrawingLabel) else "dimension"
                raise HTTPException(404, f"no {what} {body.item_id} on {body.drawing_id}")
    session = session_of(request)

    def run() -> CommandResponse:
        with session.lock:
            current = session.current().project
            try:
                applied = _apply(current, body, members, base)
                changed = revalidated(applied.project)
            except cmd.UnknownIdError as error:
                raise HTTPException(404, str(error)) from error
            except cmd.CommandError as error:
                raise HTTPException(422, str(error)) from error
            except ValidationError as error:
                raise HTTPException(422, str(error.errors()[0]["msg"])) from error
            if changed != current:
                session.apply(applied.label, changed)
            response = project_response(session.current())
        return CommandResponse(
            **dict(response), view=model_view(response.project), created=list(applied.created)
        )

    return run_session_action(run)


def _apply(
    project: Project,
    body: DrawingCommand,
    members: tuple[str, ...],
    base: DrawingEdit | None,
) -> cmd.Applied:
    match body:
        case MoveDrawingLabel():
            return draw.move_label(
                project, body.drawing_id, members, base, body.item_id, body.dx_mm, body.dy_mm
            )
        case MoveDrawingDimension():
            return draw.move_dimension(
                project, body.drawing_id, members, base, body.item_id, body.offset_mm, body.along_mm
            )
        case ResetDrawingItem():
            return draw.reset_item(project, body.drawing_id, members, base, body.item_id)
        case AddDrawingNote():
            return draw.add_note(project, body.drawing_id, members, base, body.text)
        case EditDrawingNote():
            return draw.edit_note(project, body.drawing_id, body.note_id, body.text)
        case DeleteDrawingNote():
            return draw.edit_note(project, body.drawing_id, body.note_id, None)
        case SetDrawingTitle():
            fields = {f: getattr(body, f) for f in body.model_fields_set - {"type", "drawing_id"}}
            return draw.set_title(project, body.drawing_id, members, base, fields)
        case SetTitleBlock():
            fields = {f: getattr(body, f) for f in body.model_fields_set - {"type"}}
            return draw.set_title_block(project, fields)
