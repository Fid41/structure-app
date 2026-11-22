"""Underlay import and placement (spec 11 step 2).

Inspect a DXF (parse once, show units, layers, warnings and a preview), then import that
inspection onto one or more storeys. Placement edits are undoable; hidden layers and
opacity are view settings (founder). The display geometry is served on its own, never in
every edit response.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from engine.io.dxf_import import check_dxf_path
from engine.io.errors import DxfImportError
from engine.io.underlay_blob import GEOMETRY_SCALE_mm, geometry_json
from engine.io.underlay_inspect import Inspection, UnknownInspectionError
from engine.io.underlay_jobs import JobStateError, JobStatus, UnknownJobError
from engine.model.commands import (
    Applied,
    CommandError,
    Location,
    PlanPoint,
    UnknownIdError,
)
from engine.model.project import Project
from engine.model.underlay_commands import (
    add_underlays,
    edit_underlay,
    remove_underlay,
    set_underlay_view,
)
from engine.model.underlays import (
    DEFAULT_OPACITY_percent,
    UnderlayDrawing,
    UnderlayExtent,
    UnderlayLayer,
)

from .grids_storeys import apply_edit
from .grids_storeys_schemas import ModelResponse
from .plan_schemas import ExtentOut
from .project import run_session_action, session_of
from .underlays_schemas import (
    EditUnderlayRequest,
    GeometryPointIn,
    ImportUnderlayRequest,
    InspectionOut,
    InspectJobOut,
    InspectRequest,
    InspectUnitsRequest,
    LayerOut,
    NodeIn,
    PointIn,
    SkippedOut,
    TransformOut,
    UnderlayGeometryOut,
    UnderlayViewRequest,
)

router = APIRouter(prefix="/project/underlays", tags=["underlays"])

_GEOMETRY_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"model": UnderlayGeometryOut, "description": "Display geometry (stored units)"}
}


@router.post("/inspect", status_code=202)
def post_inspect(body: InspectRequest, request: Request) -> InspectJobOut:
    """Start parsing a DXF for import on a worker thread (any running inspect is
    cancelled). Bad paths are refused at once; parse errors end the job as failed."""
    path = Path(body.path)
    if not path.is_absolute():
        raise HTTPException(status_code=422, detail="path must be absolute")
    try:
        check_dxf_path(path)
    except DxfImportError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    session = session_of(request)

    def start() -> InspectJobOut:
        with session.lock:  # only to check a project is open; the parse runs without it
            session.current()
            return _job_out(session.inspect_jobs.start(path, body.units))

    return run_session_action(start)


@router.get("/inspect/{job_id}")
def get_inspect_job(job_id: str, request: Request) -> InspectJobOut:
    """State of an inspect job: running (phase, entities processed), done, failed, cancelled."""
    session = session_of(request)

    def status() -> InspectJobOut:
        session.current()
        return _job_out(_job(lambda: session.inspect_jobs.get(job_id)))

    return run_session_action(status)


@router.post("/inspect/{job_id}/cancel")
def post_cancel_inspect(job_id: str, request: Request) -> InspectJobOut:
    """Cancel an inspect job; a finished job is returned as it is."""
    session = session_of(request)

    def cancel() -> InspectJobOut:
        session.current()
        return _job_out(_job(lambda: session.inspect_jobs.cancel(job_id)))

    return run_session_action(cancel)


@router.post("/inspect/{job_id}/units")
def post_inspect_units(job_id: str, body: InspectUnitsRequest, request: Request) -> InspectJobOut:
    """Process the held drawing in these units (a file without units, or a units change
    after a warning): the file is not read again."""
    session = session_of(request)

    def units() -> InspectJobOut:
        session.current()
        try:
            return _job_out(_job(lambda: session.inspect_jobs.set_units(job_id, body.units)))
        except JobStateError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    return run_session_action(units)


@router.get(
    "/inspections/{inspection_id}/geometry", response_class=Response, responses=_GEOMETRY_RESPONSE
)
def get_inspection_geometry(inspection_id: str, request: Request) -> Response:
    """Preview geometry of an inspected file (drawing frame, stored units)."""
    session = session_of(request)

    def geometry() -> Response:
        with session.lock:
            session.current()
            try:
                inspection = session.inspections.get(inspection_id)
            except UnknownInspectionError as error:
                raise HTTPException(status_code=404, detail=str(error)) from error
        return _json(geometry_json(inspection.geometry, inspection_id))

    return run_session_action(geometry)


@router.get(
    "/drawings/{drawing_id}/geometry", response_class=Response, responses=_GEOMETRY_RESPONSE
)
def get_drawing_geometry(drawing_id: str, request: Request) -> Response:
    """Display geometry of an imported underlay drawing (the view's transform places it)."""
    session = session_of(request)

    def geometry() -> Response:
        with session.lock:
            try:
                blob = session.geometry(drawing_id)
            except KeyError:
                raise HTTPException(
                    status_code=404, detail=f"no underlay drawing {drawing_id}"
                ) from None
        return _json(geometry_json(blob, drawing_id))

    return run_session_action(geometry)


@router.post("")
def post_underlay(body: ImportUnderlayRequest, request: Request) -> ModelResponse:
    """Import an inspected DXF onto the chosen storeys (one drawing, one undo step)."""
    session = session_of(request)
    labels: list[str] = []

    def change(project: Project) -> Project:
        try:
            inspection = session.inspections.get(body.inspection_id)
        except UnknownInspectionError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        drawing = _drawing(session.new_drawing_id(), inspection)
        layer_names = {layer.name for layer in drawing.layers}
        hidden = (
            [layer.name for layer in drawing.layers if not layer.visible_in_file]
            if body.hidden_layers is None
            else body.hidden_layers
        )
        unknown = sorted(set(hidden) - layer_names)
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown layer {', '.join(unknown)}")
        applied = _run(
            lambda: add_underlays(
                project,
                drawing,
                body.storey_ids,
                _base(body.base_point),
                _location(body.target),
                body.rotation_deg,
                hidden,
                replace=body.replace,
                opacity_percent=(
                    DEFAULT_OPACITY_percent
                    if body.opacity_percent is None
                    else body.opacity_percent
                ),
            )
        )
        session.add_geometry(drawing.id, inspection.geometry)
        labels.append(applied.label)
        return applied.project

    response = apply_edit(request, change, lambda _: labels[-1])
    session.inspect_jobs.release_all()  # imported: the held drawing is no longer needed
    return response


@router.put("/{underlay_id}")
def put_underlay(underlay_id: str, body: EditUnderlayRequest, request: Request) -> ModelResponse:
    """Move the base point or the target, or turn the underlay (undoable)."""
    labels: list[str] = []

    def change(project: Project) -> Project:
        applied = _run(
            lambda: edit_underlay(
                project,
                underlay_id,
                None if body.base_point is None else _base(body.base_point),
                None if body.target is None else _location(body.target),
                body.rotation_deg,
            )
        )
        labels.append(applied.label)
        return applied.project

    return apply_edit(request, change, lambda _: labels[-1])


@router.post("/{underlay_id}/view")
def post_underlay_view(
    underlay_id: str, body: UnderlayViewRequest, request: Request
) -> ModelResponse:
    """Hidden layers, opacity and shown: a view setting, not recorded in undo (founder)."""

    def change(project: Project) -> Project:
        try:
            return set_underlay_view(
                project, underlay_id, body.hidden_layers, body.opacity_percent, body.visible
            )
        except UnknownIdError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    return apply_edit(request, change, None)


@router.delete("/{underlay_id}")
def delete_underlay(underlay_id: str, request: Request) -> ModelResponse:
    labels: list[str] = []

    def change(project: Project) -> Project:
        applied = _run(lambda: remove_underlay(project, underlay_id))
        labels.append(applied.label)
        return applied.project

    return apply_edit(request, change, lambda _: labels[-1])


def _run(command: Callable[[], Applied]) -> Applied:
    try:
        return command()
    except UnknownIdError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except CommandError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _job(lookup: Callable[[], JobStatus]) -> JobStatus:
    try:
        return lookup()
    except UnknownJobError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _job_out(status: JobStatus) -> InspectJobOut:
    path = status.path
    return InspectJobOut(
        job_id=status.id,
        file_name=path.name,
        source_path=str(path),
        state=status.state,
        phase=status.phase,
        entities_processed=status.entities,
        inspection=None if status.inspection is None else _inspection_out(status.inspection),
        error=status.error,
        can_change_units=status.can_change_units,
    )


def _base(point: PointIn | GeometryPointIn) -> PlanPoint:
    """The base point in drawing-frame mm; a geometry vertex is converted here."""
    if isinstance(point, GeometryPointIn):
        return PlanPoint(point.geometry_x * GEOMETRY_SCALE_mm, point.geometry_y * GEOMETRY_SCALE_mm)
    return PlanPoint(point.x_mm, point.y_mm)


def _location(target: PointIn | NodeIn) -> Location:
    if isinstance(target, NodeIn):
        return target.node
    return PlanPoint(target.x_mm, target.y_mm)


def _drawing(drawing_id: str, inspection: Inspection) -> UnderlayDrawing:
    d = inspection.drawing
    extent = None
    if d.extent is not None:
        extent = UnderlayExtent(
            min_x_mm=d.extent.min[0],
            min_y_mm=d.extent.min[1],
            max_x_mm=d.extent.max[0],
            max_y_mm=d.extent.max[1],
        )
    return UnderlayDrawing(
        id=drawing_id,
        file_name=d.file_name,
        source_path=str(inspection.path),
        sha256=inspection.sha256,
        units=d.units,
        layers=tuple(
            UnderlayLayer(
                name=layer.name,
                entity_count=layer.entity_count,
                visible_in_file=layer.visible_in_file,
            )
            for layer in d.layers
        ),
        entity_count=d.entity_count,
        extent=extent,
    )


def _inspection_out(inspection: Inspection) -> InspectionOut:
    d = inspection.drawing
    extent = None
    if d.extent is not None:
        extent = ExtentOut(
            min_x_mm=d.extent.min[0],
            min_y_mm=d.extent.min[1],
            max_x_mm=d.extent.max[0],
            max_y_mm=d.extent.max[1],
        )
    size = len(inspection.geometry)
    memory = inspection.memory_bytes
    return InspectionOut(
        inspection_id=inspection.id,
        file_name=d.file_name,
        source_path=str(inspection.path),
        sha256=inspection.sha256,
        units=d.units,
        units_from_file=d.units_from_file,
        units_warning=d.units_warning,
        layers=[
            LayerOut(name=x.name, entity_count=x.entity_count, visible_in_file=x.visible_in_file)
            for x in d.layers
        ],
        extent=extent,
        entity_count=d.entity_count,
        skipped=[SkippedOut(entity_type=t, count=n) for t, n in d.skipped],
        warnings=list(inspection.warnings),
        geometry_bytes=size,
        geometry_text=f"{size / 1e6:.1f} MB",
        memory_text=None if memory is None else f"{memory / 1e9:.1f} GB",
        preview_transform=TransformOut(
            a=GEOMETRY_SCALE_mm, b=0.0, c=0.0, d=GEOMETRY_SCALE_mm, e=0.0, f=0.0
        ),
    )


def _json(content: bytes) -> Response:
    return Response(content=content, media_type="application/json")
