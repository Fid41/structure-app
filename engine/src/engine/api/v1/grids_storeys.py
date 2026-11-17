"""/api/v1/project grids and storeys: add, edit, delete, reorder (spec 09 step 1).

Every edit replaces the open project through `ProjectSession.edit` (autosaved) after all
model checks pass again; a refused edit changes nothing. Inputs arrive in m and are
converted to mm here, the one place that does (founder, unit 3.1). Storey levels are
stacked by the engine from the base level and the heights (founder, unit 3.4).
Errors: no project 409, unknown id 404, a broken rule 422 with its message.
"""

from collections.abc import Callable, Iterable

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from engine.calc_trace.display import format_fixed, length_text_m, level_text_m
from engine.model.geometry import Grid, GridAxis, GridLine, Storey, stack_storeys
from engine.model.grid_entry import Bays, GridEntryError, check_count, check_spacing, parse_bays
from engine.model.grid_labels import next_label
from engine.model.project import Project, revalidated
from engine.units import m_to_mm, mm_to_m

from .grids_storeys_schemas import (
    AddLinesRequest,
    BaseLevelRequest,
    GridIn,
    GridLineOut,
    GridOut,
    GridsStoreysResponse,
    GridsStoreysView,
    NextLabels,
    StoreyIn,
    StoreyOrderRequest,
    StoreyOut,
)
from .project import project_response, run_session_action, session_of

router = APIRouter(prefix="/project")

GRID_ID_PREFIX = "G"
STOREY_ID_PREFIX = "S"
# The m view is rounded to 1 µm, dropping float noise from the m → mm → m round trip.
VIEW_DECIMALS_m = 6
ANGLE_DECIMALS_deg = 3


def _view_m(value_mm: float) -> float:
    return round(mm_to_m(value_mm), VIEW_DECIMALS_m) + 0.0  # + 0.0: no negative zero


def grids_storeys_view(project: Project) -> GridsStoreysView:
    """The engine-made m view of the grids and storeys, for the tables (step 2)."""
    grids = []
    for grid in project.grids:
        seen_mm: dict[GridAxis, float] = {}
        lines = []
        for line in grid.lines:
            before_mm = seen_mm.get(line.axis)
            seen_mm[line.axis] = line.offset_mm
            spacing_m = None if before_mm is None else _view_m(line.offset_mm - before_mm)
            offset_m = _view_m(line.offset_mm)
            lines.append(
                GridLineOut(
                    label=line.label,
                    axis=line.axis,
                    offset_m=offset_m,
                    spacing_m=spacing_m,
                    offset_text=length_text_m(offset_m),
                    spacing_text=None if spacing_m is None else length_text_m(spacing_m),
                )
            )
        origin_x_m, origin_y_m = _view_m(grid.origin_x_mm), _view_m(grid.origin_y_mm)
        grids.append(
            GridOut(
                id=grid.id,
                grid_type=grid.grid_type,
                origin_x_m=origin_x_m,
                origin_y_m=origin_y_m,
                angle_deg=grid.angle_deg,
                origin_x_text=length_text_m(origin_x_m),
                origin_y_text=length_text_m(origin_y_m),
                angle_text=format_fixed(grid.angle_deg, ANGLE_DECIMALS_deg),
                lines=lines,
                next_labels=NextLabels(
                    x=_suggested(grid, "x", project.settings.skip_io_labels),
                    y=_suggested(grid, "y", project.settings.skip_io_labels),
                ),
            )
        )
    storeys = [_storey_out(s) for s in project.storeys]
    base_level_m = _view_m(project.settings.base_level_mm)
    return GridsStoreysView(
        base_level_m=base_level_m,
        base_level_text=level_text_m(base_level_m),
        grids=grids,
        storeys=storeys,
    )


def _storey_out(storey: Storey) -> StoreyOut:
    level_m, height_m = _view_m(storey.level_mm), _view_m(storey.height_mm)
    return StoreyOut(
        id=storey.id,
        name=storey.name,
        level_m=level_m,
        height_m=height_m,
        level_text=level_text_m(level_m),
        height_text=length_text_m(height_m),
    )


def _suggested(grid: Grid, axis: GridAxis, skip_io: bool) -> str | None:
    on_axis = [line.label for line in grid.lines if line.axis == axis]
    taken = {line.label for line in grid.lines}
    return next_label(on_axis[-1] if on_axis else None, axis, taken, skip_io=skip_io)


def _bays(body: AddLinesRequest) -> Bays:
    try:
        if body.text is not None:
            return parse_bays(body.text)
        count = check_count(body.count if body.count is not None else 1)
        return Bays(count=count, spacing_m=check_spacing(body.spacing_m or 0.0))
    except GridEntryError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _appended(grid: Grid, body: AddLinesRequest, skip_io: bool) -> Grid:
    """`grid` with lines added after the last line on the axis (founder: append only).

    The first line of an axis is always at the grid origin: it is added on its own
    (no spacing), or comes first in a bay entry ("5 × 6.0" on an empty axis = 6 lines).
    """
    on_axis = [line for line in grid.lines if line.axis == body.axis]
    if body.text is None and body.spacing_m is None:
        if on_axis:
            raise HTTPException(
                status_code=422,
                detail=f"the {body.axis} axis already has lines; give the spacing of the new line",
            )
        offsets_mm = [0.0]
    else:
        if not on_axis and body.text is None and body.count is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"the first line on the {body.axis} axis is at the grid origin;"
                    " add it without a spacing"
                ),
            )
        bays = _bays(body)
        offsets_mm = [] if on_axis else [0.0]
        start_mm = on_axis[-1].offset_mm if on_axis else 0.0
        offsets_mm += [start_mm + m_to_mm(bays.spacing_m) * (n + 1) for n in range(bays.count)]
    if body.label is not None and len(offsets_mm) != 1:
        raise HTTPException(
            status_code=422,
            detail=f"label is allowed only when one line is added (this adds {len(offsets_mm)})",
        )
    last = on_axis[-1].label if on_axis else None
    taken = {line.label for line in grid.lines}
    added: list[GridLine] = []
    for offset_mm in offsets_mm:
        label = body.label or next_label(last, body.axis, taken, skip_io=skip_io)
        if label is None:
            raise HTTPException(
                status_code=422,
                detail=f"no label follows {last}; give the label of the new line",
            )
        added.append(GridLine(label=label, axis=body.axis, offset_mm=offset_mm))
        taken.add(label)
        last = label
    return grid.model_copy(update={"lines": (*grid.lines, *added)})


def _grid(grid_id: str, body: GridIn) -> Grid:
    """Convert the m input to a mm `Grid` (founder rule, unit 3.4): the first line on an
    axis given by spacing is at the grid origin (its spacing must be 0); every other
    spacing is the distance from the previous line on the axis. Offsets are absolute."""
    previous_mm: dict[GridAxis, float] = {}
    lines = []
    for line in body.lines:
        if line.offset_m is not None:
            offset_mm = m_to_mm(line.offset_m)
        elif line.axis not in previous_mm:
            if line.spacing_m != 0:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"line {line.label}: the first line on the {line.axis} axis is at the"
                        " grid origin, so its spacing must be 0 (or give offset_m)"
                    ),
                )
            offset_mm = 0.0
        else:
            offset_mm = previous_mm[line.axis] + m_to_mm(line.spacing_m or 0.0)
        previous_mm[line.axis] = offset_mm
        lines.append(GridLine(label=line.label, axis=line.axis, offset_mm=offset_mm))
    return Grid(
        id=grid_id,
        grid_type=body.grid_type,
        origin_x_mm=m_to_mm(body.origin_x_m),
        origin_y_mm=m_to_mm(body.origin_y_m),
        angle_deg=body.angle_deg,
        lines=tuple(lines),
    )


def _next_id(prefix: str, taken: Iterable[str]) -> str:
    used = set(taken)
    number = 1
    while f"{prefix}{number}" in used:
        number += 1
    return f"{prefix}{number}"


def _index(ids: list[str], wanted: str, what: str) -> int:
    if wanted not in ids:
        raise HTTPException(status_code=404, detail=f"no {what} {wanted}")
    return ids.index(wanted)


def _message(error: ValidationError) -> str:
    return "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in error.errors())


def _apply(request: Request, change: Callable[[Project], Project]) -> GridsStoreysResponse:
    """Build the changed project, check it fully, then hand it to the session."""
    session = session_of(request)

    def edit() -> GridsStoreysResponse:
        with session.lock:
            current = session.current().project
            try:
                changed = revalidated(change(current))
            except ValidationError as error:
                raise HTTPException(status_code=422, detail=_message(error)) from error
            if changed != current:
                session.edit(changed)
            response = project_response(session.current())
        return GridsStoreysResponse(**dict(response), view=grids_storeys_view(response.project))

    return run_session_action(edit)


def _with_storeys(project: Project, storeys: Iterable[Storey]) -> Project:
    stacked = stack_storeys(project.settings.base_level_mm, storeys)
    return project.model_copy(update={"storeys": stacked})


@router.get("/grids-storeys")
def get_grids_storeys(request: Request) -> GridsStoreysResponse:
    """The open project with its grids and storeys in m."""
    return _apply(request, lambda project: project)


@router.post("/grids")
def post_grid(body: GridIn, request: Request) -> GridsStoreysResponse:
    """Add a grid; the engine gives it the next free id (G1, G2, ...)."""

    def change(project: Project) -> Project:
        grid = _grid(_next_id(GRID_ID_PREFIX, (g.id for g in project.grids)), body)
        return project.model_copy(update={"grids": (*project.grids, grid)})

    return _apply(request, change)


@router.put("/grids/{grid_id}")
def put_grid(grid_id: str, body: GridIn, request: Request) -> GridsStoreysResponse:
    """Replace a grid's type, origin, angle and lines."""

    def change(project: Project) -> Project:
        grids = list(project.grids)
        grids[_index([g.id for g in grids], grid_id, "grid")] = _grid(grid_id, body)
        return project.model_copy(update={"grids": tuple(grids)})

    return _apply(request, change)


@router.post("/grids/{grid_id}/lines")
def post_grid_lines(grid_id: str, body: AddLinesRequest, request: Request) -> GridsStoreysResponse:
    """Append bays after the last line on an axis (quick entry "5 × 6.0" or count + spacing);
    the engine labels them (A → B …, skipping I and O when the project setting says so)."""

    def change(project: Project) -> Project:
        grids = list(project.grids)
        i = _index([g.id for g in grids], grid_id, "grid")
        grids[i] = _appended(grids[i], body, project.settings.skip_io_labels)
        return project.model_copy(update={"grids": tuple(grids)})

    return _apply(request, change)


@router.delete("/grids/{grid_id}")
def delete_grid(grid_id: str, request: Request) -> GridsStoreysResponse:
    def change(project: Project) -> Project:
        _index([g.id for g in project.grids], grid_id, "grid")
        grids = tuple(g for g in project.grids if g.id != grid_id)
        return project.model_copy(update={"grids": grids})

    return _apply(request, change)


@router.post("/storeys")
def post_storey(body: StoreyIn, request: Request) -> GridsStoreysResponse:
    """Add a storey on top; the engine gives it the next free id (S1, S2, ...)."""

    def change(project: Project) -> Project:
        storey_id = _next_id(STOREY_ID_PREFIX, (s.id for s in project.storeys))
        height_mm = m_to_mm(body.height_m)
        storey = Storey(id=storey_id, name=body.name, level_mm=0.0, height_mm=height_mm)
        return _with_storeys(project, (*project.storeys, storey))

    return _apply(request, change)


@router.put("/storeys/{storey_id}")
def put_storey(storey_id: str, body: StoreyIn, request: Request) -> GridsStoreysResponse:
    """Rename a storey or change its height; every storey above moves with it."""

    def change(project: Project) -> Project:
        storeys = list(project.storeys)
        i = _index([s.id for s in storeys], storey_id, "storey")
        update = {"name": body.name, "height_mm": m_to_mm(body.height_m)}
        storeys[i] = storeys[i].model_copy(update=update)
        return _with_storeys(project, storeys)

    return _apply(request, change)


@router.delete("/storeys/{storey_id}")
def delete_storey(storey_id: str, request: Request) -> GridsStoreysResponse:
    """Remove a storey (refused while an element uses it); the storeys above restack."""

    def change(project: Project) -> Project:
        _index([s.id for s in project.storeys], storey_id, "storey")
        return _with_storeys(project, (s for s in project.storeys if s.id != storey_id))

    return _apply(request, change)


@router.post("/storeys/order")
def post_storey_order(body: StoreyOrderRequest, request: Request) -> GridsStoreysResponse:
    """Put the storeys in this order (lowest first) and restack their levels."""

    def change(project: Project) -> Project:
        by_id = {s.id: s for s in project.storeys}
        if sorted(body.ids) != sorted(by_id):
            raise HTTPException(status_code=422, detail="ids must list every storey exactly once")
        return _with_storeys(project, (by_id[i] for i in body.ids))

    return _apply(request, change)


@router.post("/storeys/base-level")
def post_base_level(body: BaseLevelRequest, request: Request) -> GridsStoreysResponse:
    """Set the level of the lowest storey; every storey level restacks from it."""

    def change(project: Project) -> Project:
        update = {"base_level_mm": m_to_mm(body.base_level_m)}
        settings = project.settings.model_copy(update=update)
        return _with_storeys(project.model_copy(update={"settings": settings}), project.storeys)

    return _apply(request, change)
