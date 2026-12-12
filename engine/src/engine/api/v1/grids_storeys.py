"""/api/v1/project grids and storeys: add, edit, delete, reorder (spec 09 step 1).

Every edit replaces the open project through `ProjectSession.edit` (autosaved) after all
model checks pass again; a refused edit changes nothing. Plan lengths arrive in the project's
length unit (mm or m; levels in m) and are converted to mm here, the one place that
does (founder, units 3.1 and 3.4). Storey levels are
stacked by the engine from the base level and the heights (founder, unit 3.4).
Errors: no project 409, unknown id 404, a broken rule 422 with its message.
"""

from collections.abc import Callable, Iterable

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from engine.calc_trace.display import (
    LENGTH_DECIMALS,
    format_fixed,
    length_text,
    level_text_m,
)
from engine.design.slab_edges import SlabEdge, panel_case_text, storey_slab_edges
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.commands import next_id, without_missing_grid_refs
from engine.model.element_geometry import (
    BeamPlan,
    ColumnPlan,
    WallPlan,
    element_plans,
    wall_plans,
)
from engine.model.elements import BarChoice, Beam, Foundation, Slab, SlabType, SoilProfile
from engine.model.foundation_geometry import FoundationPlan, foundation_plans
from engine.model.geometry import Grid, GridAxis, GridLine, Storey, stack_storeys
from engine.model.grid_entry import (
    BAY_ENTRY_EXAMPLE,
    Bays,
    GridEntryError,
    check_count,
    check_spacing,
    parse_bays,
)
from engine.model.grid_geometry import (
    DimensionRow,
    GridGeometry,
    Point,
    Vector,
    grid_geometry,
    plan_extent,
)
from engine.model.grid_intersections import grid_intersections
from engine.model.grid_labels import next_label
from engine.model.node_follow import nodes_following_grids
from engine.model.panels import IRREGULAR_NOTE, Panel, detect_panels, label_point, matching
from engine.model.project import ElementStatus, Project, revalidated
from engine.model.settings import LengthUnit, ProjectSettings
from engine.model.tree import TreeNode, expanded_keys, grid_tree_text, model_tree, tree_keys
from engine.model.tree_counts import StoreyCounts, foundation_count, storey_element_counts
from engine.model.underlay_commands import without_underlays_on
from engine.units import MM_PER_LENGTH_UNIT, length_to_mm, m_to_mm, mm_to_m
from engine.validation.cantilevers import is_cantilever
from engine.validation.slabs import slab_issues

from .grids_storeys_schemas import (
    AddLinesRequest,
    BaseLevelRequest,
    BeamBarsTextOut,
    BeamPlanOut,
    ColumnPlanOut,
    CursorFormat,
    DimensionRowOut,
    ElementCounts,
    FoundationPlanOut,
    GridIn,
    GridLineOut,
    GridOut,
    GridVisibilityRequest,
    IntersectionOut,
    LineRefOut,
    ModelResponse,
    ModelView,
    NextLabels,
    PanelOut,
    SlabEdgeOut,
    SlabPlanOut,
    SoilOut,
    StoreyIn,
    StoreyOrderRequest,
    StoreyOut,
    TreeExpandedRequest,
    TreeNodeOut,
    VectorOut,
    WallPlanOut,
)
from .plan_schemas import ExtentOut, PointOut
from .project import project_response, run_session_action, session_of
from .underlay_view import underlays_out

router = APIRouter(prefix="/project")

GRID_ID_PREFIX = "G"
STOREY_ID_PREFIX = "S"
# View numbers are rounded to 1 um, dropping float noise from the unit round trip.
VIEW_DECIMALS_mm = 3
ANGLE_DECIMALS_deg = 3
DIRECTION_DECIMALS = 12  # unit vectors and text angles, float noise dropped


def _view(value_mm: float, unit: LengthUnit) -> float:
    """mm to the length unit for the view (+ 0.0: no negative zero)."""
    return round(value_mm, VIEW_DECIMALS_mm) / MM_PER_LENGTH_UNIT[unit] + 0.0


def _view_m(value_mm: float) -> float:
    return round(mm_to_m(value_mm), VIEW_DECIMALS_mm + 3) + 0.0


def _mm(value_mm: float) -> float:
    """World mm for the view, rounded to 1 µm (+ 0.0: no negative zero)."""
    return round(value_mm, VIEW_DECIMALS_mm) + 0.0


def _point(point: Point) -> PointOut:
    return PointOut(
        x_mm=round(point.x_mm, VIEW_DECIMALS_mm) + 0.0,
        y_mm=round(point.y_mm, VIEW_DECIMALS_mm) + 0.0,
    )


def _vector(vector: Vector) -> VectorOut:
    return VectorOut(
        x=round(vector.x, DIRECTION_DECIMALS) + 0.0, y=round(vector.y, DIRECTION_DECIMALS) + 0.0
    )


def _dimension(row: DimensionRow, unit: LengthUnit) -> DimensionRowOut:
    return DimensionRowOut(
        axis=row.axis,
        kind=row.kind,
        row=row.row,
        points=[_point(p) for p in row.points],
        texts=[length_text(_view(length_mm, unit), unit) for length_mm in row.lengths_mm],
        direction=_vector(row.direction),
        outward=_vector(row.outward),
        text_angle_deg=round(row.text_angle_deg, DIRECTION_DECIMALS) + 0.0,
    )


def _tree_out(node: TreeNode) -> TreeNodeOut:
    return TreeNodeOut(
        key=node.key,
        kind=node.kind,
        icon=node.icon,
        label=node.label,
        detail=node.detail,
        count=node.count,
        select_key=node.select_key,
        storey_id=node.storey_id,
        visible=node.visible,
        children=[_tree_out(child) for child in node.children],
    )


def _extent(geometries: list[GridGeometry]) -> ExtentOut | None:
    extent = plan_extent(geometries)
    if extent is None:
        return None
    low = _point(Point(extent.min_x_mm, extent.min_y_mm))
    high = _point(Point(extent.max_x_mm, extent.max_y_mm))
    return ExtentOut(min_x_mm=low.x_mm, min_y_mm=low.y_mm, max_x_mm=high.x_mm, max_y_mm=high.y_mm)


def model_view(project: Project) -> ModelView:
    """The engine-made view of the grids and storeys for the tables: lengths in the
    project's length unit with display text, levels in m (spec 09 step 2)."""
    unit = project.settings.length_unit
    grids = []
    geometries = [grid_geometry(grid) for grid in project.grids]
    hidden = set(project.view.hidden_grid_ids)
    counts = storey_element_counts(project)
    for grid, geometry in zip(project.grids, geometries, strict=True):
        seen_mm: dict[GridAxis, float] = {}
        lines = []
        for line, drawn in zip(grid.lines, geometry.lines, strict=True):
            before_mm = seen_mm.get(line.axis)
            seen_mm[line.axis] = line.offset_mm
            spacing = None if before_mm is None else _view(line.offset_mm - before_mm, unit)
            offset = _view(line.offset_mm, unit)
            lines.append(
                GridLineOut(
                    label=line.label,
                    axis=line.axis,
                    offset=offset,
                    spacing=spacing,
                    offset_text=length_text(offset, unit),
                    spacing_text=None if spacing is None else length_text(spacing, unit),
                    start=_point(drawn.start),
                    end=_point(drawn.end),
                    direction=_vector(drawn.direction),
                )
            )
        origin_x, origin_y = _view(grid.origin_x_mm, unit), _view(grid.origin_y_mm, unit)
        grids.append(
            GridOut(
                id=grid.id,
                grid_type=grid.grid_type,
                origin_x=origin_x,
                origin_y=origin_y,
                angle_deg=grid.angle_deg,
                origin_x_text=length_text(origin_x, unit),
                origin_y_text=length_text(origin_y, unit),
                angle_text=format_fixed(grid.angle_deg, ANGLE_DECIMALS_deg),
                lines=lines,
                next_labels=NextLabels(
                    x=_suggested(grid, "x", project.settings.skip_io_labels),
                    y=_suggested(grid, "y", project.settings.skip_io_labels),
                ),
                dimensions=[_dimension(row, unit) for row in geometry.dimensions],
                visible=grid.id not in hidden,
                extent=_extent([geometry]),
                tree_text=grid_tree_text(grid),
            )
        )
    base_level_m = _view_m(project.settings.base_level_mm)
    tree = model_tree(project)
    columns, beams = element_plans(project)
    status = {r.element_id: r.status for r in project.results}
    panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    return ModelView(
        length_unit=unit,
        length_unit_label=unit,
        bay_entry_example=BAY_ENTRY_EXAMPLE[unit],
        base_level_m=base_level_m,
        base_level_text=level_text_m(base_level_m),
        grids=grids,
        storeys=[_storey_out(s, unit, counts[s.id]) for s in project.storeys],
        plan_extent=_extent(
            [g for grid, g in zip(project.grids, geometries, strict=True) if grid.id not in hidden]
        ),
        foundation_count=foundation_count(project),
        intersections=[
            IntersectionOut(
                point=_point(i.point),
                label=i.label,
                sources=[LineRefOut(grid_id=s.grid_id, line_label=s.line_label) for s in i.sources],
            )
            for i in grid_intersections([g for g in project.grids if g.id not in hidden])
        ],
        tree=_tree_out(tree),
        tree_expanded=list(expanded_keys(project, tree)),
        columns=[_column_out(c, status) for c in columns],
        beams=[
            _beam_out(b, status, is_cantilever(project, b.beam), project.settings.bar_prefix())
            for b in beams
        ],
        walls=[_wall_out(w, status) for w in wall_plans(project)],
        slabs=_slabs_out(project, panels, status),
        panels=_panels_out(project, panels),
        foundations=[_foundation_out(project, f, status) for f in foundation_plans(project)],
        soils=[_soil_out(project, s) for s in project.soils],
        underlays=underlays_out(project),
        cursor=CursorFormat(
            mm_per_unit=MM_PER_LENGTH_UNIT[unit], decimals=LENGTH_DECIMALS[unit], unit_label=unit
        ),
    )


CANTILEVER_NOTE = "(cant.)"


def size_text(b_mm: float, h_mm: float) -> str:
    """ "230×450": b × h in whole millimetres (sizes are whole mm by the model rule)."""
    return f"{format_fixed(b_mm, 0)}×{format_fixed(h_mm, 0)}"


def _column_out(plan: ColumnPlan, status: dict[str, ElementStatus]) -> ColumnPlanOut:
    c = plan.column
    return ColumnPlanOut(
        id=c.id,
        label=c.id,
        label_text=c.id,
        size_text=size_text(c.b_mm, c.h_mm),
        node=c.node,
        storey_ids=list(plan.storey_ids),
        centre=_point(plan.centre),
        b_mm=c.b_mm,
        h_mm=c.h_mm,
        angle_deg=c.angle_deg,
        outline=[_point(p) for p in plan.outline],
        status=status.get(c.id, "not_designed"),
    )


def _beam_out(
    plan: BeamPlan, status: dict[str, ElementStatus], cantilever: bool, prefix: str
) -> BeamPlanOut:
    b = plan.beam
    return BeamPlanOut(
        id=b.id,
        label=b.id,
        label_text=b.id,
        size_text=size_text(b.b_mm, b.h_mm),
        storey_id=b.storey_id,
        start_node=b.start_node,
        end_node=b.end_node,
        start=_point(plan.start),
        end=_point(plan.end),
        b_mm=b.b_mm,
        h_mm=b.h_mm,
        outline=[_point(p) for p in plan.outline],
        label_point=_point(plan.label_point),
        text_angle_deg=round(plan.text_angle_deg, DIRECTION_DECIMALS) + 0.0,
        status=status.get(b.id, "not_designed"),
        is_cantilever=cantilever,
        free_end=_point(plan.end) if cantilever else None,
        note_text=CANTILEVER_NOTE if cantilever else None,
        bars_text=BeamBarsTextOut(
            bottom=_bars_text(b.bars.bottom if b.bars else None, prefix),
            top_start=_bars_text(b.bars.top_start if b.bars else None, prefix),
            top_end=_bars_text(b.bars.top_end if b.bars else None, prefix),
        ),
    )


def _bars_text(choice: BarChoice | None, prefix: str) -> str | None:
    return None if choice is None else choice.arrangement().label(prefix)


CORE_NOTE = "(core)"
TYPE_TEXT: dict[SlabType, str] = {
    "one_way": "one-way",
    "two_way": "two-way",
    "irregular": "irregular",
}


def _wall_out(plan: WallPlan, status: dict[str, ElementStatus]) -> WallPlanOut:
    w = plan.wall
    return WallPlanOut(
        id=w.id,
        label_text=w.id,
        size_text=format_fixed(w.thickness_mm, 0),
        note_text=CORE_NOTE if w.is_core else None,
        storey_ids=list(plan.storey_ids),
        nodes=list(w.polyline),
        points=[_point(p) for p in plan.points],
        outlines=[[_point(p) for p in outline] for outline in plan.outlines],
        thickness_mm=w.thickness_mm,
        is_core=w.is_core,
        label_point=_point(plan.label_point),
        text_angle_deg=round(plan.text_angle_deg, DIRECTION_DECIMALS) + 0.0,
        status=status.get(w.id, "not_designed"),
    )


def _slabs_out(
    project: Project, panels: dict[str, tuple[Panel, ...]], status: dict[str, ElementStatus]
) -> list[SlabPlanOut]:
    issues: dict[str, str] = {}
    for slab_id, message in slab_issues(project):  # one line per problem, joined
        issues[slab_id] = f"{issues[slab_id]}; {message}" if slab_id in issues else message
    slabs: list[SlabPlanOut] = []
    edges = {
        k: v for storey in project.storeys for k, v in storey_slab_edges(project, storey.id).items()
    }
    for e in project.elements:
        if not isinstance(e, Slab):
            continue
        own = edges.get(e.id)
        polygon = _slab_polygon(project, e, panels[e.storey_id])
        slabs.append(
            SlabPlanOut(
                id=e.id,
                label_text=e.id,
                size_text=format_fixed(e.thickness_mm, 0),
                type_text=CANTILEVER_TEXT if e.cantilever else TYPE_TEXT[e.slab_type],
                note_text=CANTILEVER_NOTE if e.cantilever else None,
                is_cantilever=e.cantilever is not None,
                storey_id=e.storey_id,
                boundary=list(e.boundary),
                slab_type=e.slab_type,
                thickness_mm=e.thickness_mm,
                polygon=None if polygon is None else [_point(p) for p in polygon],
                label_point=None if polygon is None else _point(label_point(polygon)),
                issue=issues.get(e.id),
                status=status.get(e.id, "not_designed"),
                edges=None if own is None else [_edge_out(x) for x in own],
                panel_case_text=None if own is None else panel_case_text(own),
            )
        )
    return slabs


def _edge_out(edge: SlabEdge) -> SlabEdgeOut:
    return SlabEdgeOut(
        start=_point(edge.start),
        end=_point(edge.end),
        is_short=edge.is_short,
        members=list(edge.members),
        detected=edge.detected,
        condition=edge.condition,
        overridden=edge.overridden,
        reason=edge.reason,
    )


CANTILEVER_TEXT = "cantilever"


def _slab_polygon(
    project: Project, slab: Slab, panels: tuple[Panel, ...]
) -> tuple[Point, ...] | None:
    """A cantilever slab's outline, or the one panel matching the slab's boundary."""
    if slab.cantilever is not None:
        beam = next(e for e in project.elements if e.id == slab.boundary[0])
        assert isinstance(beam, Beam)
        return cantilever_outline(project, beam, slab.cantilever)
    found = matching(panels, slab.boundary)
    return found[0].polygon if len(found) == 1 else None


def _panels_out(project: Project, panels: dict[str, tuple[Panel, ...]]) -> list[PanelOut]:
    unit = project.settings.length_unit
    slabs = [e for e in project.elements if isinstance(e, Slab)]
    out: list[PanelOut] = []
    for storey_id, on_storey in panels.items():
        for i, panel in enumerate(on_storey, start=1):
            unique = len(matching(on_storey, panel.members)) == 1
            slab = next(
                (
                    s.id
                    for s in slabs
                    if unique
                    and s.cantilever is None
                    and s.storey_id == storey_id
                    and set(s.boundary) == panel.member_set
                ),
                None,
            )
            out.append(
                PanelOut(
                    key=f"{storey_id}:{i}",
                    storey_id=storey_id,
                    polygon=[_point(p) for p in panel.polygon],
                    members=list(panel.members),
                    shape=panel.shape,
                    suggested_type=panel.suggested_type,
                    type_text=TYPE_TEXT[panel.suggested_type],
                    lx_text=_length_text(panel.lx_mm, unit),
                    ly_text=_length_text(panel.ly_mm, unit),
                    note=IRREGULAR_NOTE if panel.shape == "irregular" else None,
                    slab_id=slab,
                    label_point=_point(label_point(panel.polygon)),
                )
            )
    return out


NOT_SIZED_NOTE = "not sized"  # nominal footprint until design (spec 22)
SOIL_DECIMALS = 1  # bearing pressure (kPa) and unit weight (kN/m³) on the Soils page


def _foundation_out(
    project: Project, plan: FoundationPlan, status: dict[str, ElementStatus]
) -> FoundationPlanOut:
    f = plan.foundation
    soil = next(s for s in project.soils if s.id == f.soil_ref)
    return FoundationPlanOut(
        id=f.id,
        label_text=f.id,
        type_text=f.foundation_type,
        note_text=(
            f"{plan.size_mm[0]:g} × {plan.size_mm[1]:g} × {plan.size_mm[2]:g}"
            if plan.size_mm
            else NOT_SIZED_NOTE
        ),
        foundation_type=f.foundation_type,
        supports=list(f.supports),
        soil_ref=f.soil_ref,
        soil_text=soil.name,
        storey_id=plan.storey_id,
        outlines=[[_point(p) for p in outline] for outline in plan.outlines],
        label_point=_point(plan.label_point),
        text_angle_deg=round(plan.text_angle_deg, DIRECTION_DECIMALS) + 0.0,
        status=status.get(f.id, "not_designed"),
        bottom_mm=_mm(plan.bottom_mm),
        top_mm=_mm(plan.top_mm),
        depth_assumed=plan.depth_assumed,
    )


def _soil_out(project: Project, soil: SoilProfile) -> SoilOut:
    unit = project.settings.length_unit
    base_mm = project.settings.base_level_mm

    def level(depth_mm: float | None) -> str | None:
        return None if depth_mm is None else level_text_m(_view_m(base_mm - depth_mm))

    founding, groundwater = soil.founding_depth_mm, soil.groundwater_depth_mm
    return SoilOut(
        id=soil.id,
        name=soil.name,
        bearing_capacity_kPa=soil.bearing_capacity_kPa,
        unit_weight_kN_per_m3=soil.unit_weight_kN_per_m3,
        founding_depth=None if founding is None else _view(founding, unit),
        groundwater_depth=None if groundwater is None else _view(groundwater, unit),
        bearing_text=f"{format_fixed(soil.bearing_capacity_kPa, SOIL_DECIMALS)} kPa",
        unit_weight_text=f"{format_fixed(soil.unit_weight_kN_per_m3, SOIL_DECIMALS)} kN/m³",
        founding_depth_text=_length_text(founding, unit),
        founding_level_text=level(founding),
        groundwater_depth_text=_length_text(groundwater, unit),
        groundwater_level_text=level(groundwater),
        allowable_basis=soil.allowable_basis,
        used_by=[
            e.id for e in project.elements if isinstance(e, Foundation) and e.soil_ref == soil.id
        ],
    )


def _length_text(value_mm: float | None, unit: LengthUnit) -> str | None:
    return None if value_mm is None else length_text(_view(value_mm, unit), unit)


def _storey_out(storey: Storey, unit: LengthUnit, counts: StoreyCounts) -> StoreyOut:
    level_m, height = _view_m(storey.level_mm), _view(storey.height_mm, unit)
    return StoreyOut(
        id=storey.id,
        name=storey.name,
        level_m=level_m,
        height=height,
        level_text=level_text_m(level_m),
        height_text=length_text(height, unit),
        element_counts=ElementCounts(
            columns=counts.columns, beams=counts.beams, slabs=counts.slabs, walls=counts.walls
        ),
        bottom_mm=_mm(storey.level_mm),
        top_mm=_mm(storey.level_mm + storey.height_mm),
    )


def _suggested(grid: Grid, axis: GridAxis, skip_io: bool) -> str | None:
    on_axis = [line.label for line in grid.lines if line.axis == axis]
    taken = {line.label for line in grid.lines}
    return next_label(on_axis[-1] if on_axis else None, axis, taken, skip_io=skip_io)


def _bays(body: AddLinesRequest, unit: LengthUnit) -> Bays:
    try:
        if body.text is not None:
            return parse_bays(body.text, unit)
        count = check_count(body.count if body.count is not None else 1)
        return Bays(count=count, spacing=check_spacing(body.spacing or 0.0, unit))
    except GridEntryError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _appended(grid: Grid, body: AddLinesRequest, settings: ProjectSettings) -> Grid:
    """`grid` with lines added after the last line on the axis (founder: append only).

    The first line of an axis is always at the grid origin: it is added on its own
    (no spacing), or comes first in a bay entry ("5 × 6.0" on an empty axis = 6 lines).
    """
    unit, skip_io = settings.length_unit, settings.skip_io_labels
    on_axis = [line for line in grid.lines if line.axis == body.axis]
    if body.text is None and body.spacing is None:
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
        bays = _bays(body, unit)
        spacing_mm = length_to_mm(bays.spacing, unit)
        offsets_mm = [] if on_axis else [0.0]
        start_mm = on_axis[-1].offset_mm if on_axis else 0.0
        offsets_mm += [start_mm + spacing_mm * (n + 1) for n in range(bays.count)]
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


def _grid(grid_id: str, body: GridIn, unit: LengthUnit) -> Grid:
    """Convert the input (length unit) to a mm `Grid` (founder, unit 3.4): the first line on an
    axis given by spacing is at the grid origin (its spacing must be 0); every other
    spacing is the distance from the previous line on the axis. Offsets are absolute."""
    previous_mm: dict[GridAxis, float] = {}
    lines = []
    for line in body.lines:
        if line.offset is not None:
            offset_mm = length_to_mm(line.offset, unit)
        elif line.axis not in previous_mm:
            if line.spacing != 0:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"line {line.label}: the first line on the {line.axis} axis is at the"
                        " grid origin, so its spacing must be 0 (or give offset)"
                    ),
                )
            offset_mm = 0.0
        else:
            offset_mm = previous_mm[line.axis] + length_to_mm(line.spacing or 0.0, unit)
        previous_mm[line.axis] = offset_mm
        lines.append(GridLine(label=line.label, axis=line.axis, offset_mm=offset_mm))
    return Grid(
        id=grid_id,
        grid_type=body.grid_type,
        origin_x_mm=length_to_mm(body.origin_x, unit),
        origin_y_mm=length_to_mm(body.origin_y, unit),
        angle_deg=body.angle_deg,
        lines=tuple(lines),
    )


def _index(ids: list[str], wanted: str, what: str) -> int:
    if wanted not in ids:
        raise HTTPException(status_code=404, detail=f"no {what} {wanted}")
    return ids.index(wanted)


def _message(error: ValidationError) -> str:
    return "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in error.errors())


Label = str | Callable[[Project], str] | None


def apply_edit(
    request: Request, change: Callable[[Project], Project], label: Label
) -> ModelResponse:
    """Build the changed project, check it fully, then hand it to the session.

    A model edit is recorded in the undo history under `label` (text, or made from the
    changed project); `label` None marks a view-only edit, which is not recorded.
    """
    session = session_of(request)

    def edit() -> ModelResponse:
        with session.lock:
            current = session.current().project
            try:
                followed = nodes_following_grids(current, change(current))
                changed = revalidated(without_missing_grid_refs(followed))
            except ValidationError as error:
                raise HTTPException(status_code=422, detail=_message(error)) from error
            if changed != current:
                if label is None:
                    session.edit(changed)
                else:
                    session.apply(label if isinstance(label, str) else label(changed), changed)
            response = project_response(session.current())
        return ModelResponse(**dict(response), view=model_view(response.project))

    return run_session_action(edit)


def _with_storeys(project: Project, storeys: Iterable[Storey]) -> Project:
    stacked = stack_storeys(project.settings.base_level_mm, storeys)
    return project.model_copy(update={"storeys": stacked})


@router.get("/grids-storeys")
def get_grids_storeys(request: Request) -> ModelResponse:
    """The open project with its grids and storeys in the length unit (levels in m)."""
    return apply_edit(request, lambda project: project, None)


@router.post("/grids")
def post_grid(body: GridIn, request: Request) -> ModelResponse:
    """Add a grid; the engine gives it the next free id (G1, G2, ...)."""

    def change(project: Project) -> Project:
        grid_id = next_id(GRID_ID_PREFIX, (g.id for g in project.grids))
        grid = _grid(grid_id, body, project.settings.length_unit)
        return project.model_copy(update={"grids": (*project.grids, grid)})

    return apply_edit(request, change, lambda p: f"Add grid {p.grids[-1].id}")


@router.put("/grids/{grid_id}")
def put_grid(grid_id: str, body: GridIn, request: Request) -> ModelResponse:
    """Replace a grid's type, origin, angle and lines."""

    def change(project: Project) -> Project:
        grids = list(project.grids)
        i = _index([g.id for g in grids], grid_id, "grid")
        grids[i] = _grid(grid_id, body, project.settings.length_unit)
        return project.model_copy(update={"grids": tuple(grids)})

    return apply_edit(request, change, f"Edit grid {grid_id}")


@router.post("/grids/{grid_id}/lines")
def post_grid_lines(grid_id: str, body: AddLinesRequest, request: Request) -> ModelResponse:
    """Append bays after the last line on an axis (quick entry "5 × 6.0" or count + spacing);
    the engine labels them (A → B …, skipping I and O when the project setting says so)."""

    def change(project: Project) -> Project:
        grids = list(project.grids)
        i = _index([g.id for g in grids], grid_id, "grid")
        grids[i] = _appended(grids[i], body, project.settings)
        return project.model_copy(update={"grids": tuple(grids)})

    return apply_edit(request, change, f"Add lines to grid {grid_id}")


@router.delete("/grids/{grid_id}")
def delete_grid(grid_id: str, request: Request) -> ModelResponse:
    def change(project: Project) -> Project:
        _index([g.id for g in project.grids], grid_id, "grid")
        grids = tuple(g for g in project.grids if g.id != grid_id)
        hidden = tuple(h for h in project.view.hidden_grid_ids if h != grid_id)
        view = project.view.model_copy(update={"hidden_grid_ids": hidden})
        return project.model_copy(update={"grids": grids, "view": view})

    return apply_edit(request, change, f"Delete grid {grid_id}")


@router.post("/grids/{grid_id}/visibility")
def post_grid_visibility(
    grid_id: str, body: GridVisibilityRequest, request: Request
) -> ModelResponse:
    """Show or hide a grid on the canvas (model tree eye toggle). A view setting saved with
    the project: it marks nothing out of date (unit 3.5c)."""

    def change(project: Project) -> Project:
        _index([g.id for g in project.grids], grid_id, "grid")
        others = tuple(h for h in project.view.hidden_grid_ids if h != grid_id)
        hidden = others if body.visible else (*others, grid_id)
        return project.model_copy(
            update={"view": project.view.model_copy(update={"hidden_grid_ids": hidden})}
        )

    return apply_edit(request, change, None)


@router.post("/view/tree")
def post_tree_expanded(body: TreeExpandedRequest, request: Request) -> ModelResponse:
    """Save which model tree nodes are expanded. Keys not in the tree are dropped; a view
    setting that marks nothing out of date (unit 3.5d)."""

    def change(project: Project) -> Project:
        existing = tree_keys(model_tree(project))
        expanded = tuple(dict.fromkeys(k for k in body.expanded if k in existing))
        if expanded == expanded_keys(project, model_tree(project)):
            return project  # unchanged: not an edit
        view = project.view.model_copy(update={"tree_expanded": expanded})
        return project.model_copy(update={"view": view})

    return apply_edit(request, change, None)


@router.post("/storeys")
def post_storey(body: StoreyIn, request: Request) -> ModelResponse:
    """Add a storey on top; the engine gives it the next free id (S1, S2, ...)."""

    def change(project: Project) -> Project:
        storey_id = next_id(STOREY_ID_PREFIX, (s.id for s in project.storeys))
        height_mm = length_to_mm(body.height, project.settings.length_unit)
        storey = Storey(id=storey_id, name=body.name, level_mm=0.0, height_mm=height_mm)
        return _with_storeys(project, (*project.storeys, storey))

    return apply_edit(request, change, lambda p: f"Add storey {p.storeys[-1].id}")


@router.put("/storeys/{storey_id}")
def put_storey(storey_id: str, body: StoreyIn, request: Request) -> ModelResponse:
    """Rename a storey or change its height; every storey above moves with it."""

    def change(project: Project) -> Project:
        storeys = list(project.storeys)
        i = _index([s.id for s in storeys], storey_id, "storey")
        height_mm = length_to_mm(body.height, project.settings.length_unit)
        update = {"name": body.name, "height_mm": height_mm}
        storeys[i] = storeys[i].model_copy(update=update)
        return _with_storeys(project, storeys)

    return apply_edit(request, change, f"Edit storey {storey_id}")


@router.delete("/storeys/{storey_id}")
def delete_storey(storey_id: str, request: Request) -> ModelResponse:
    """Remove a storey (refused while an element uses it); the storeys above restack. Its
    underlay goes with it, in the same undo step (founder, spec 11 step 2)."""

    def change(project: Project) -> Project:
        _index([s.id for s in project.storeys], storey_id, "storey")
        project = without_underlays_on(project, storey_id)
        return _with_storeys(project, (s for s in project.storeys if s.id != storey_id))

    return apply_edit(request, change, f"Delete storey {storey_id}")


@router.post("/storeys/order")
def post_storey_order(body: StoreyOrderRequest, request: Request) -> ModelResponse:
    """Put the storeys in this order (lowest first) and restack their levels."""

    def change(project: Project) -> Project:
        by_id = {s.id: s for s in project.storeys}
        if sorted(body.ids) != sorted(by_id):
            raise HTTPException(status_code=422, detail="ids must list every storey exactly once")
        return _with_storeys(project, (by_id[i] for i in body.ids))

    return apply_edit(request, change, "Reorder storeys")


@router.post("/storeys/base-level")
def post_base_level(body: BaseLevelRequest, request: Request) -> ModelResponse:
    """Set the level of the lowest storey; every storey level restacks from it."""

    def change(project: Project) -> Project:
        update = {"base_level_mm": m_to_mm(body.base_level_m)}
        settings = project.settings.model_copy(update=update)
        return _with_storeys(project.model_copy(update={"settings": settings}), project.storeys)

    return apply_edit(request, change, "Set base level")
