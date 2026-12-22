"""POST /api/v1/commands: every element and soil edit is a command (spec 10 step 1b).

The engine converts plan points from the project length unit to mm (the one place), runs
the command, checks the whole changed project and records it in the undo history under the
command's label. A refused command changes nothing. Errors: no project 409, unknown id 404,
a broken rule 422 with its message. `delete_elements` with `dry_run` returns what would be
deleted (the element, its dependents and their loads) without changing anything.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import JsonValue, ValidationError

from engine.model import commands as cmd
from engine.model import footing_commands as footings
from engine.model.copy_storey import CopyReport, copy_storey
from engine.model.geometry import GridLineRef
from engine.model.project import Project, revalidated
from engine.units import length_to_mm

from .commands_schemas import (
    AddBeam,
    AddCantileverSlab,
    AddColumn,
    AddFoundation,
    AddSlab,
    AddSoil,
    AddWall,
    CombinePads,
    Command,
    CommandResponse,
    CopiedOut,
    CopyReportOut,
    CopyStorey,
    DeleteElements,
    DeletePreviewOut,
    DeleteSoil,
    EditSoil,
    FreeEndIn,
    Location,
    MoveColumn,
    NodeIn,
    PlanPointMmIn,
    RotateColumns,
    SetProperty,
    SkippedOut,
    UseStrap,
)
from .drawing_edit_schemas import DrawingCommand
from .drawings import run_drawing_command
from .grids_storeys import model_view
from .loads import reapply_preview, run_load_command
from .loads_schemas import PresetPreviewOut, ReapplyPreset
from .project import project_response, run_session_action, session_of

router = APIRouter()


def _location(at: Location, project: Project) -> cmd.Location:
    if isinstance(at, NodeIn):
        return at.node
    if isinstance(at, PlanPointMmIn):
        return cmd.PlanPoint(at.x_mm, at.y_mm)
    unit = project.settings.length_unit
    return cmd.PlanPoint(length_to_mm(at.x, unit), length_to_mm(at.y, unit))


def _end(end: Location | FreeEndIn, project: Project) -> cmd.Location | cmd.FreeEnd:
    if not isinstance(end, FreeEndIn):
        return _location(end, project)
    along = (
        None if end.along is None else GridLineRef(grid_id=end.along.grid_id, label=end.along.label)
    )
    toward = cmd.PlanPoint(end.toward_x_mm, end.toward_y_mm)
    return cmd.FreeEnd(toward, length_to_mm(end.length, project.settings.length_unit), along)


# Depths entered in m carry float noise (1.1 m -> 1100.0000000000002 mm); the stored value
# is whole mm, so the converted depth is rounded to 1 um before that check.
DEPTH_ROUND_OFF_DECIMALS = 3


def _depth_mm(value: float | None, project: Project) -> float | None:
    if value is None:
        return None
    return round(length_to_mm(value, project.settings.length_unit), DEPTH_ROUND_OFF_DECIMALS)


_DEPTH_FIELDS = {"founding_depth": "founding_depth_mm", "groundwater_depth": "groundwater_depth_mm"}


def _soil_fields(body: AddSoil | EditSoil, project: Project) -> dict[str, JsonValue]:
    """The soil fields sent, depths converted to stored mm. For an edit only the fields
    in the request (an unsent field keeps its value); for an add every field."""
    sent = body.model_fields_set - {"type", "id"} if isinstance(body, EditSoil) else None
    fields: dict[str, JsonValue] = {}
    for name in (
        "name",
        "bearing_capacity_kPa",
        "unit_weight_kN_per_m3",
        "allowable_basis",
        *_DEPTH_FIELDS,
    ):
        if sent is not None and name not in sent:
            continue
        value = getattr(body, name)
        if name in _DEPTH_FIELDS:
            fields[_DEPTH_FIELDS[name]] = _depth_mm(value, project)
        else:
            fields[name] = value
    return fields


def _run(project: Project, body: Command) -> cmd.Applied:
    match body:
        case AddColumn():
            at = _location(body.at, project)
            return cmd.add_column(
                project,
                at,
                body.storey_from,
                body.storey_to,
                body.b_mm,
                body.h_mm,
                body.angle_deg,
            )
        case AddBeam():
            start, end = _location(body.start, project), _end(body.end, project)
            return cmd.add_beam(
                project, body.storey_id, start, end, body.b_mm, body.h_mm, body.flange
            )
        case AddSlab():
            inside = None if body.at is None else _location(body.at, project)
            assert not isinstance(inside, str)
            return cmd.add_slab(
                project, body.storey_id, body.boundary, body.slab_type, body.thickness_mm, inside
            )
        case AddCantileverSlab():
            return cmd.add_cantilever_slab(
                project,
                body.storey_id,
                body.support,
                length_to_mm(body.projection, project.settings.length_unit),
                cmd.PlanPoint(body.toward_x_mm, body.toward_y_mm),
                body.thickness_mm,
            )
        case AddWall():
            points = [_location(p, project) for p in body.points]
            return cmd.add_wall(
                project, body.storey_from, body.storey_to, points, body.thickness_mm, body.is_core
            )
        case AddFoundation():
            return cmd.add_foundation(project, body.foundation_type, body.supports, body.soil_ref)
        case CombinePads():
            return footings.combine_pads(project, tuple(body.ids))
        case UseStrap():
            return footings.use_strap(project, body.id)
        case MoveColumn():
            return cmd.move_column(project, body.id, _location(body.to, project))
        case RotateColumns():
            return cmd.rotate_columns(project, body.ids)
        case SetProperty():
            return cmd.set_property(project, body.ids, body.field, body.value)
        case DeleteElements():
            return cmd.delete_elements(project, body.ids)
        case AddSoil():
            return cmd.add_soil(project, _soil_fields(body, project))
        case EditSoil():
            return cmd.edit_soil(project, body.id, _soil_fields(body, project))
        case DeleteSoil():
            return cmd.delete_soil(project, body.id)
        case CopyStorey():  # handled with its report in post_command
            raise AssertionError("copy_storey is not a plain command")
        case _:
            assert not isinstance(body, DrawingCommand)
            return run_load_command(project, body)


def _report_out(report: CopyReport) -> CopyReportOut:
    return CopyReportOut(
        copied=[
            CopiedOut(id=c.id, source_id=c.source_id, storey_id=c.storey_id) for c in report.copied
        ],
        skipped=[
            SkippedOut(
                source_id=s.source_id, storey_id=s.storey_id, reason=s.reason, detail=s.detail
            )
            for s in report.skipped
        ],
        summary_text=report.summary_text,
    )


def _message(error: ValidationError) -> str:
    return "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in error.errors())


@router.post("/commands")
def post_command(body: Command, request: Request) -> CommandResponse:
    """Apply one editing command to the open project (undoable)."""
    if isinstance(body, DrawingCommand):  # needs the drawing catalog, built outside the lock
        return run_drawing_command(body, request)
    session = session_of(request)

    def run() -> CommandResponse:
        with session.lock:
            current = session.current().project
            created: list[str] = []
            preview: DeletePreviewOut | None = None
            copy_report: CopyReportOut | None = None
            preset_preview: PresetPreviewOut | None = None
            try:
                if isinstance(body, CopyStorey):
                    # One full model check on the result: a failure refuses the whole copy
                    # (422 with the reason) and nothing changes (founder).
                    result = copy_storey(current, body.source, body.targets)
                    copy_report = _report_out(result.report)
                    changed = revalidated(result.project)
                    created = [c.id for c in result.report.copied]
                    if not body.dry_run and changed != current:
                        session.apply(result.label, changed)
                elif isinstance(body, ReapplyPreset) and body.dry_run:
                    preset_preview = reapply_preview(current, body)
                elif isinstance(body, DeleteElements) and body.dry_run:
                    found = cmd.preview_delete(current, body.ids)
                    preview = DeletePreviewOut(
                        elements=list(found.elements),
                        dependents=list(found.dependents),
                        loads=list(found.loads),
                        warnings=list(found.warnings),
                    )
                else:
                    applied = _run(current, body)
                    changed = revalidated(applied.project)
                    created = list(applied.created)
                    if changed != current:
                        session.apply(applied.label, changed)
            except cmd.UnknownIdError as error:
                raise HTTPException(status_code=404, detail=str(error)) from error
            except cmd.CommandError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            except ValidationError as error:
                raise HTTPException(status_code=422, detail=_message(error)) from error
            response = project_response(session.current())
        return CommandResponse(
            **dict(response),
            view=model_view(response.project),
            created=created,
            preview=preview,
            copy_report=copy_report,
            preset_preview=preset_preview,
        )

    return run_session_action(run)
