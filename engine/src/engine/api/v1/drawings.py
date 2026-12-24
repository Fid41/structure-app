"""Member drawing endpoints (spec 26 step 2, unit 6.4a): the list of drawings and one drawing's
scene, from the stored designs. The catalog is built in the request (the marks and bar runs
once, about 1 s for 4 storeys) and kept for the project's model revision and stored results;
a drawing is laid out when first opened. The engineer's drawing edits and the title block are
applied on top of the cached drawing (6.4b): editing them never rebuilds the catalog."""

import re

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError

from engine.design.errors import DesignInputError
from engine.drawings.bar_targets import NotEditableError, bar_target, bar_values
from engine.drawings.catalog import DrawingCatalog, UnknownDrawingError
from engine.drawings.edits import effective_edit, is_label
from engine.drawings.printing import check_print, chosen_scales, print_sheets, shown
from engine.drawings.scales import allowed_scales
from engine.drawings.scene import Dimension, DrawingHead
from engine.model import commands as cmd
from engine.model import drawing_commands as draw
from engine.model.drawing_edits import DrawingEdit
from engine.model.project import Project, revalidated
from engine.reports.drawing_dxf import build_drawing_dxf, build_drawings_zip, file_stem
from engine.reports.drawing_pdf import build_drawings_pdf

from .beam_results import PDF
from .commands_schemas import CommandResponse
from .drawing_edit_schemas import (
    AddDrawingNote,
    BarTargetOut,
    DeleteDrawingNote,
    DrawingCommand,
    EditDrawingNote,
    MoveDrawingDimension,
    MoveDrawingLabel,
    ResetDrawingItem,
    SetDrawingBars,
    SetDrawingTitle,
    SetTitleBlock,
    SetViewScale,
)
from .drawings_schemas import (
    DrawingHeadOut,
    DrawingListOut,
    DrawingOut,
    DrawingsPdfRequest,
    DrawingsZipRequest,
    PrintCheckOut,
    PrintCheckRow,
)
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
        out, edit, defaults = shown(catalog, project, drawing_id)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {drawing_id}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    number = catalog.default_number(drawing_id)
    return DrawingOut.of_drawing(out, edit, project.title_block, defaults, number)


@router.post(
    "/results/drawings.pdf",
    response_class=Response,
    responses={200: {"content": {PDF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def post_drawings_pdf(request: Request, body: DrawingsPdfRequest) -> Response:
    """The chosen drawings as they are shown (scales, moves, notes, title fields) on sheets of
    one paper size, in one PDF (6.5c-1); refused with every reason at once (422)."""
    catalog, project = _catalog(request)
    try:
        pages = print_sheets(catalog, project, body.drawing_ids, body.paper)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {error.args[0]}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    name = project.settings.name or "project"
    pdf = build_drawings_pdf(pages, f"{name} – drawings")
    file_name = re.sub(r"[^A-Za-z0-9._ -]", "-", f"{name}-drawings.pdf")
    disposition = {"Content-Disposition": f'attachment; filename="{file_name}"'}
    return Response(pdf, media_type=PDF, headers=disposition)


@router.post("/results/drawings/print-check")
def post_print_check(request: Request, body: DrawingsPdfRequest) -> PrintCheckOut:
    """A dry run of the print (6.5c-2): each chosen drawing laid out by the same rule as the
    PDF, printable or with the reason the print would give; changes nothing."""
    catalog, project = _catalog(request)
    try:
        checks = [check_print(catalog, project, d, body.paper) for d in body.drawing_ids]
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {error.args[0]}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    rows = [
        PrintCheckRow(
            drawing_id=c.drawing_id,
            title=c.title,
            printable=c.reason is None,
            reason=c.reason,
            sheets=len(c.pages),
            clashes=c.clashes,
        )
        for c in checks
    ]
    return PrintCheckOut(paper=body.paper, drawings=rows)


DXF = "application/dxf"
ZIP = "application/zip"


def _dxf_of(catalog: DrawingCatalog, project: Project, drawing_id: str) -> tuple[str, bytes]:
    head = catalog.head(drawing_id)
    if head.reason:
        raise DesignInputError(f"{head.title}: {head.reason}")
    drawing, edit, _ = shown(catalog, project, drawing_id)
    notes = [n.text for n in edit.notes] if edit else []
    return drawing.title, build_drawing_dxf(drawing, notes)


def _attachment(data: bytes, media: str, name: str) -> Response:
    file_name = re.sub(r"[^A-Za-z0-9._ -]", "-", name)
    disposition = {"Content-Disposition": f'attachment; filename="{file_name}"'}
    return Response(data, media_type=media, headers=disposition)


@router.get(
    "/results/drawings/{drawing_id}/dxf",
    response_class=Response,
    responses={200: {"content": {DXF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def get_drawing_dxf(request: Request, drawing_id: str) -> Response:
    """The drawing as shown, model space at 1:1 in mm (6.6); 422 when it cannot be drawn."""
    catalog, project = _catalog(request)
    try:
        title, data = _dxf_of(catalog, project, drawing_id)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {drawing_id}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    return _attachment(data, DXF, f"{file_stem(title)}.dxf")


@router.post(
    "/results/drawings.zip",
    response_class=Response,
    responses={200: {"content": {ZIP: {"schema": {"type": "string", "format": "binary"}}}}},
)
def post_drawings_zip(request: Request, body: DrawingsZipRequest) -> Response:
    """One DXF per chosen drawing in a .zip (6.6); refused with every reason at once."""
    catalog, project = _catalog(request)
    files: list[tuple[str, bytes]] = []
    reasons: list[str] = []
    for drawing_id in body.drawing_ids:
        try:
            files.append(_dxf_of(catalog, project, drawing_id))
        except UnknownDrawingError as error:
            raise HTTPException(404, f"no drawing {drawing_id}") from error
        except DesignInputError as error:
            reasons.append(str(error))
    if reasons:
        raise HTTPException(422, "Cannot export: " + "; ".join(reasons))
    name = project.settings.name or "project"
    return _attachment(build_drawings_zip(files), ZIP, f"{name}-drawings.zip")


@router.get("/results/drawings/{drawing_id}/bars")
def get_bar_target(request: Request, drawing_id: str, item: str) -> BarTargetOut:
    """What the label `item` stands for and whether it is changed from the drawing (6.4b-3)."""
    catalog, project = _catalog(request)
    try:
        head = catalog.head(drawing_id)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {drawing_id}") from error
    try:
        target = bar_target(project, head, item)
    except NotEditableError as reason:
        return BarTargetOut(
            editable=False, reason=str(reason), what="", form="", current="", members=[]
        )
    return BarTargetOut(
        editable=True, reason="", what=target.what, form=target.form,  # type: ignore[arg-type]
        current=target.current, members=list(head.members),
    )  # fmt: skip


def _set_bars(project: Project, body: SetDrawingBars, head: DrawingHead) -> cmd.Applied:
    try:
        target = bar_target(project, head, body.item_id)
    except NotEditableError as reason:
        raise cmd.CommandError(str(reason)) from reason
    if body.member is not None and body.member not in head.members:
        raise cmd.UnknownIdError(f"{body.member} is not on {head.id}")
    places = [p for p in target.places if body.member in (None, p.member)]
    if not places:
        raise cmd.CommandError(f"{target.what}: no element to change on {head.id}")
    try:
        values = bar_values(project, places, body.text.strip())
    except ValueError as error:
        raise cmd.CommandError(f"{target.what}: {error}") from error
    for key, value in values.items():
        element_id, field = key.split("|")
        project = cmd.set_property(project, [element_id], field, value).project  # type: ignore[arg-type]
    who = body.member or f"{len(head.members)} member{'s' if len(head.members) > 1 else ''}"
    return cmd.Applied(project, f"Change {target.what.lower()} on {who}")


def run_drawing_command(body: DrawingCommand, request: Request) -> CommandResponse:
    """A drawing edit (one undo step, marks nothing out of date). The drawing and the moved
    item must exist; the drawing's members and any inherited edit come from the catalog."""
    members: tuple[str, ...] = ()
    base: DrawingEdit | None = None
    at = draw.At(0, 0)  # the scale of the view edited (moves, reset, view scale)
    bar_head: DrawingHead | None = None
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
        bar_head = head
        own, inherited_from = effective_edit(project, head)
        base = own if inherited_from else None
        defaults = {v.id: v.scale for v in base_drawing.views}
        try:
            shown = catalog.drawing(body.drawing_id, chosen_scales(own))
        except DesignInputError as error:
            raise HTTPException(422, str(error)) from error
        if isinstance(body, SetViewScale):
            if body.view_id not in defaults:
                raise HTTPException(404, f"no view {body.view_id} on {body.drawing_id}")
            offered = allowed_scales(head.kind, body.view_id)
            if body.scale not in offered and body.scale != defaults[body.view_id]:
                choices = ", ".join(f"1:{n}" for n in offered)
                raise HTTPException(
                    422, f"{body.view_id}: 1:{body.scale} is not offered ({choices})"
                )
            at = draw.At(body.scale, defaults[body.view_id])
        if isinstance(body, MoveDrawingLabel | MoveDrawingDimension | ResetDrawingItem):
            views = {i.id: v for v in shown.views for i in v.items}
            items = {i.id: i for v in shown.views for i in v.items}
            item = items.get(body.item_id)
            if body.item_id in views:
                view = views[body.item_id]
                at = draw.At(view.scale, defaults.get(view.id, view.scale))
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
                if isinstance(body, SetDrawingBars):
                    assert bar_head is not None
                    applied = _set_bars(current, body, bar_head)
                else:
                    applied = _apply(current, body, members, base, at)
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
    at: draw.At,
) -> cmd.Applied:
    match body:
        case MoveDrawingLabel():
            return draw.move_label(
                project, body.drawing_id, members, base, body.item_id, body.dx_mm, body.dy_mm, at
            )
        case MoveDrawingDimension():
            return draw.move_dimension(
                project, body.drawing_id, members, base, body.item_id, body.offset_mm,
                body.along_mm, at,
            )  # fmt: skip
        case ResetDrawingItem():
            return draw.reset_item(project, body.drawing_id, members, base, body.item_id, at)
        case SetViewScale():
            return draw.set_view_scale(project, body.drawing_id, members, base, body.view_id, at)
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
        case SetDrawingBars():  # run by run_drawing_command with the drawing's head
            raise AssertionError("set_drawing_bars needs the drawing's head")
