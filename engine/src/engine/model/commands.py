"""Model editing commands (spec 10 step 1b): pure functions, project in → project out.

Lengths are mm (the API converts from the project unit). Each command returns the changed
project (not yet re-validated: the caller runs every model check before using it), a label
for the undo history and the ids it created. Rules:

- Points become nodes: an existing node within `NODE_MERGE_TOLERANCE_mm` is reused,
  otherwise a new node `N<n>` records the grid lines it lies on (`Node.grid_lines`).
- Ids: the first free number per prefix (C, B, S, W, F; soils SP), unique across elements.
- New elements take their size from `ProjectSettings.default_sizes` unless one is given.
- A pad placed under several columns becomes one pad per column, in one command.
- Deleting elements also deletes their dependents (slabs bounded by a deleted beam or wall,
  foundations under a deleted column or wall) and everything attached to the deleted ones
  (loads, results, overrides, drawing edits), in one command (founder). `preview_delete`
  lists them first, for the UI's confirmation.
- Nodes no element uses are removed after every command.
- A slab goes in a panel (closed loop of beams/walls, `panels.py`), picked by a point inside
  it; its type must fit the panel's shape (unit 3.7). A cantilever slab runs along one beam
  with a slab across it (`cantilever_slabs.py`).
- A beam end may be free (spec 10 step 2d): a length from the start point toward a point
  or along a grid line through the start. Its tip node records no grid lines, so it follows
  its start node (`node_follow`). A cantilever that would not be held is refused.
"""

import itertools
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError

from engine.design.errors import DesignInputError
from engine.design.slab_edges import override_conflicts
from engine.detailing.bars import parse_bars
from engine.model.cantilever_slabs import (
    CantileverSlabError,
    back_slab,
    problems,
    side_toward,
)
from engine.model.elements import (
    BarChoice,
    Beam,
    BeamFlange,
    Column,
    COLUMN_ANGLE_MAX_deg,
    Element,
    Foundation,
    FoundationType,
    Slab,
    SlabType,
    SoilProfile,
    Wall,
)
from engine.model.geometry import Grid, GridLineRef, Node
from engine.model.grid_geometry import Point
from engine.model.node_follow import grid_local
from engine.model.panels import detect_panels, matching, panel_at, slab_panel, type_problem
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project
from engine.validation.cantilevers import is_cantilever, is_held, unsupported_message

COLUMN_PREFIX = "C"
BEAM_PREFIX = "B"
SLAB_PREFIX = "S"
WALL_PREFIX = "W"
FOUNDATION_PREFIX = "F"
SOIL_PREFIX = "SP"
NODE_PREFIX = "N"

# Fields `set_property` may change, per element kind (multi-select edit, spec 10).
EDITABLE_FIELDS: dict[str, frozenset[str]] = {
    "column": frozenset(
        {"b_mm", "h_mm", "angle_deg", "storey_from", "storey_to", "bars", "link_mm"}
    ),
    "beam": frozenset({"b_mm", "h_mm", "flange", "bars", "link_legs"}),
    "slab": frozenset({"slab_type", "thickness_mm", "cantilever", "edge_overrides"}),
    "wall": frozenset({"thickness_mm", "is_core", "storey_from", "storey_to"}),
    "foundation": frozenset({"foundation_type", "soil_ref", "size", "bars"}),
}


class CommandError(ValueError):
    """The command cannot be applied (422 with the message)."""


class UnknownIdError(LookupError):
    """The command names an element or soil that does not exist (404)."""


@dataclass(frozen=True)
class PlanPoint:
    x_mm: float
    y_mm: float


Location = PlanPoint | str  # a plan point, or an existing node id


@dataclass(frozen=True)
class FreeEnd:
    """A beam end `length_mm` from the start point: toward `toward`, or along the grid line
    `along` (which must pass through the start point) in the sense of `toward`."""

    toward: PlanPoint
    length_mm: float
    along: GridLineRef | None = None


@dataclass(frozen=True)
class Applied:
    project: Project
    label: str
    created: tuple[str, ...] = ()


@dataclass(frozen=True)
class DeletePreview:
    elements: tuple[str, ...]  # the ids asked for
    dependents: tuple[str, ...]  # slabs and foundations that go with them
    loads: tuple[str, ...]  # applied loads on any of them
    warnings: tuple[str, ...] = ()  # beams left as unsupported cantilevers (not deleted)


def next_id(prefix: str, taken: Iterable[str]) -> str:
    """`prefix` + the first number not in `taken` (G1, S2, C3, ...)."""
    used = set(taken)
    number = 1
    while f"{prefix}{number}" in used:
        number += 1
    return f"{prefix}{number}"


# --- nodes -------------------------------------------------------------------------------


def grid_lines_through(grids: Sequence[Grid], x_mm: float, y_mm: float) -> tuple[GridLineRef, ...]:
    """Every grid line (extended without end) that passes within the merge tolerance."""
    refs: list[GridLineRef] = []
    for grid in grids:
        u_mm, v_mm = grid_local(grid, x_mm, y_mm)
        for line in grid.lines:
            along = u_mm if line.axis == "x" else v_mm
            if abs(along - line.offset_mm) <= NODE_MERGE_TOLERANCE_mm:
                refs.append(GridLineRef(grid_id=grid.id, label=line.label))
    return tuple(refs)


def node_at(project: Project, at: Location) -> tuple[Project, str]:
    """The node at `at`: the named one, an existing one within the tolerance, or a new one."""
    if isinstance(at, str):
        if at not in {n.id for n in project.nodes}:
            raise UnknownIdError(f"no node {at}")
        return project, at
    for n in project.nodes:
        if math.hypot(n.x_mm - at.x_mm, n.y_mm - at.y_mm) <= NODE_MERGE_TOLERANCE_mm:
            return project, n.id
    node = Node(
        id=next_id(NODE_PREFIX, (n.id for n in project.nodes)),
        x_mm=at.x_mm,
        y_mm=at.y_mm,
        grid_lines=grid_lines_through(project.grids, at.x_mm, at.y_mm),
    )
    return project.model_copy(update={"nodes": (*project.nodes, node)}), node.id


def without_unused_nodes(project: Project) -> Project:
    used: set[str] = set()
    for e in project.elements:
        if isinstance(e, Column):
            used.add(e.node)
        elif isinstance(e, Beam):
            used.update((e.start_node, e.end_node))
        elif isinstance(e, Wall):
            used.update(e.polyline)
    used.update(u.target_node for u in project.underlays)  # underlay alignment (spec 11)
    nodes = tuple(n for n in project.nodes if n.id in used)
    return project if nodes == project.nodes else project.model_copy(update={"nodes": nodes})


def without_missing_grid_refs(project: Project) -> Project:
    """Drop node refs to grid lines that no longer exist (a grid edit); nodes stay put."""
    lines = {(g.id, line.label) for g in project.grids for line in g.lines}
    nodes = tuple(
        n.model_copy(
            update={"grid_lines": tuple(r for r in n.grid_lines if (r.grid_id, r.label) in lines)}
        )
        for n in project.nodes
    )
    return project if nodes == project.nodes else project.model_copy(update={"nodes": nodes})


# --- adding elements ---------------------------------------------------------------------


ElementModel = type[Slab] | type[Beam] | type[Column] | type[Wall] | type[Foundation]


def _added(
    project: Project, prefix: str, kind: str, build: ElementModel, **fields: object
) -> Applied:
    element_id = next_id(prefix, (e.id for e in project.elements))
    try:
        element = build.model_validate({"id": element_id, **fields})
    except ValidationError as error:
        raise CommandError(_message(error)) from error
    changed = project.model_copy(update={"elements": (*project.elements, element)})
    return Applied(without_unused_nodes(changed), f"Add {kind} {element_id}", (element_id,))


def add_column(
    project: Project,
    at: Location,
    storey_from: str,
    storey_to: str | None = None,
    b_mm: float | None = None,
    h_mm: float | None = None,
    angle_deg: float | None = None,
) -> Applied:
    """A column at `at`; with no angle given it takes the angle of the grid it sits on."""
    sizes = project.settings.default_sizes
    project, node = node_at(project, at)
    return _added(
        project,
        COLUMN_PREFIX,
        "column",
        Column,
        node=node,
        storey_from=storey_from,
        storey_to=storey_to or storey_from,
        b_mm=sizes.column_b_mm if b_mm is None else b_mm,
        h_mm=sizes.column_h_mm if h_mm is None else h_mm,
        angle_deg=_grid_angle_deg(project, node) if angle_deg is None else angle_deg,
    )


def _grid_angle_deg(project: Project, node_id: str) -> float:
    """The angle of the grid the node lies on, in (-90, 90]: the grid with the most lines
    through the node (an intersection beats a single line), the first on a tie; 0 off
    every grid."""
    node = next(n for n in project.nodes if n.id == node_id)
    grids = {g.id: g for g in project.grids}
    counts = Counter(ref.grid_id for ref in node.grid_lines if ref.grid_id in grids)
    if not counts:
        return 0.0
    grid_id = max(counts, key=lambda g: counts[g])  # first-seen wins a tie
    return quarter_turned(grids[grid_id].angle_deg, 0)


def quarter_turned(angle_deg: float, quarter_turns: int) -> float:
    """`angle_deg` turned by 90° steps, brought into (-90, 90] (a rectangle repeats every
    half turn)."""
    turned = (angle_deg + 90.0 * quarter_turns) % 180.0  # [0, 180)
    return turned - 180.0 if turned > COLUMN_ANGLE_MAX_deg else turned


def add_beam(
    project: Project,
    storey_id: str,
    start: Location,
    end: Location | FreeEnd,
    b_mm: float | None = None,
    h_mm: float | None = None,
    flange: BeamFlange | None = None,
) -> Applied:
    sizes = project.settings.default_sizes
    project, start_node = node_at(project, start)
    if isinstance(end, FreeEnd):
        project, end_node = _free_end_node(project, start_node, end)
    else:
        project, end_node = node_at(project, end)
    if start_node == end_node:
        raise CommandError("a beam needs two different points")
    applied = _added(
        project,
        BEAM_PREFIX,
        "beam",
        Beam,
        storey_id=storey_id,
        start_node=start_node,
        end_node=end_node,
        b_mm=sizes.beam_b_mm if b_mm is None else b_mm,
        h_mm=sizes.beam_h_mm if h_mm is None else h_mm,
        flange=flange,
        end_condition="free" if isinstance(end, FreeEnd) else "supported",
    )
    beam = _element(applied.project, applied.created[0])
    assert isinstance(beam, Beam)
    if is_cantilever(applied.project, beam) and not is_held(applied.project, beam):
        raise CommandError(unsupported_message(beam.id))
    return applied


def _free_end_node(project: Project, start_node: str, end: FreeEnd) -> tuple[Project, str]:
    """The tip node of a free end: an existing node within the tolerance, or a new node
    with no grid lines (it follows its start node, not the grid)."""
    if not (math.isfinite(end.length_mm) and end.length_mm > 0):
        raise CommandError("the cantilever length must be more than 0")
    origin = next(n for n in project.nodes if n.id == start_node)
    dx, dy = end.toward.x_mm - origin.x_mm, end.toward.y_mm - origin.y_mm
    if math.hypot(dx, dy) <= NODE_MERGE_TOLERANCE_mm:
        raise CommandError("point away from the start point to give the direction")
    if end.along is not None:
        ux, uy = _line_direction(project, end.along, origin)
        sense = 1.0 if dx * ux + dy * uy >= 0 else -1.0
        ux, uy = sense * ux, sense * uy
    else:
        norm = math.hypot(dx, dy)
        ux, uy = dx / norm, dy / norm
    tip = PlanPoint(origin.x_mm + end.length_mm * ux, origin.y_mm + end.length_mm * uy)
    for n in project.nodes:
        if math.hypot(n.x_mm - tip.x_mm, n.y_mm - tip.y_mm) <= NODE_MERGE_TOLERANCE_mm:
            return project, n.id
    node = Node(
        id=next_id(NODE_PREFIX, (n.id for n in project.nodes)), x_mm=tip.x_mm, y_mm=tip.y_mm
    )
    return project.model_copy(update={"nodes": (*project.nodes, node)}), node.id


def _line_direction(project: Project, ref: GridLineRef, through: Node) -> tuple[float, float]:
    """Unit direction of grid line `ref`, which must pass through `through`."""
    grid = next((g for g in project.grids if g.id == ref.grid_id), None)
    line = None if grid is None else next((ln for ln in grid.lines if ln.label == ref.label), None)
    if grid is None or line is None:
        raise CommandError(f"no grid line {ref.label} in grid {ref.grid_id}")
    if ref not in grid_lines_through((grid,), through.x_mm, through.y_mm):
        raise CommandError(
            f"grid line {ref.label} ({ref.grid_id}) does not pass through the start point"
        )
    angle = math.radians(grid.angle_deg)
    if line.axis == "x":  # x lines run along the grid's v axis
        return -math.sin(angle), math.cos(angle)
    return math.cos(angle), math.sin(angle)


def add_slab(
    project: Project,
    storey_id: str,
    boundary: Sequence[str] | None = None,
    slab_type: SlabType | None = None,
    thickness_mm: float | None = None,
    at: PlanPoint | None = None,
) -> Applied:
    """A slab in a panel: picked by a point inside it (`at`, the innermost panel), or by its
    boundary beams and walls, which must close exactly one panel (founder). The type defaults
    to the panel's suggestion and must fit the panel's shape (unit 3.7)."""
    if (boundary is None) == (at is None):
        raise CommandError("give either a point inside the panel or its boundary, not both")
    if storey_id not in {s.id for s in project.storeys}:
        raise CommandError(f"unknown storey {storey_id}")
    panels = detect_panels(project, storey_id)
    if at is not None:
        panel = panel_at(panels, Point(at.x_mm, at.y_mm))
        if panel is None:
            raise CommandError(
                f"no closed panel here: click inside beams or walls that close a loop"
                f" on storey {storey_id}"
            )
        boundary = panel.members
    assert boundary is not None
    found = matching(panels, boundary)
    if len(found) > 1:
        raise CommandError(
            "the beams and walls around this panel also bound another panel;"
            " add a beam or wall to tell them apart"
        )
    if not found:
        raise CommandError(
            f"no closed panel has the boundary {', '.join(boundary)} on storey {storey_id};"
            " a slab needs beams or walls that close a loop"
        )
    panel = found[0]
    taken = [
        e.id
        for e in project.elements
        if isinstance(e, Slab) and e.storey_id == storey_id and set(e.boundary) == set(boundary)
    ]
    if taken:
        raise CommandError(f"this panel already has slab {taken[0]}")
    chosen = slab_type or panel.suggested_type
    thickness = project.settings.default_sizes.slab_thickness_mm
    applied = _added(
        project,
        SLAB_PREFIX,
        "slab",
        Slab,
        storey_id=storey_id,
        boundary=tuple(boundary),
        slab_type=chosen,
        thickness_mm=thickness if thickness_mm is None else thickness_mm,
    )
    problem = type_problem(applied.created[0], chosen, panel)
    if problem:
        raise CommandError(problem)
    return applied


def add_cantilever_slab(
    project: Project,
    storey_id: str,
    support: str,
    projection_mm: float,
    toward: PlanPoint,
    thickness_mm: float | None = None,
) -> Applied:
    """A cantilever slab along beam `support`, on the side `toward` lies, `projection_mm`
    clear of the beam's outer face (unit 3.7, founder). One-way; refused without a slab
    across the beam or where it would overlap a panel or another cantilever slab."""
    if storey_id not in {s.id for s in project.storeys}:
        raise CommandError(f"unknown storey {storey_id}")
    beam = _element(project, support)
    if not isinstance(beam, Beam) or beam.storey_id != storey_id:
        raise CommandError(f"{support} is not a beam on storey {storey_id}")
    if not (math.isfinite(projection_mm) and projection_mm > 0):
        raise CommandError("the cantilever projection must be more than 0")
    try:
        side = side_toward(project, beam, Point(toward.x_mm, toward.y_mm))
    except CantileverSlabError as error:
        raise CommandError(str(error)) from error
    thickness = project.settings.default_sizes.slab_thickness_mm
    applied = _added(
        project,
        SLAB_PREFIX,
        "slab",
        Slab,
        storey_id=storey_id,
        boundary=(support,),
        slab_type="one_way",
        thickness_mm=thickness if thickness_mm is None else thickness_mm,
        cantilever={"projection_mm": projection_mm, "side": side},
    )
    slab = _element(applied.project, applied.created[0])
    assert isinstance(slab, Slab)
    found = problems(applied.project, slab, detect_panels(applied.project, storey_id))
    if found:
        raise CommandError(found[0])
    return applied


def add_wall(
    project: Project,
    storey_from: str,
    storey_to: str | None,
    points: Sequence[Location],
    thickness_mm: float | None = None,
    is_core: bool = False,
) -> Applied:
    polyline: list[str] = []
    for point in points:
        project, node = node_at(project, point)
        polyline.append(node)
    if any(a == b for a, b in itertools.pairwise(polyline)):
        raise CommandError("a wall cannot have two consecutive points at the same place")
    thickness = project.settings.default_sizes.wall_thickness_mm
    return _added(
        project,
        WALL_PREFIX,
        "wall",
        Wall,
        storey_from=storey_from,
        storey_to=storey_to or storey_from,
        polyline=tuple(polyline),
        thickness_mm=thickness if thickness_mm is None else thickness_mm,
        is_core=is_core,
    )


def add_foundation(
    project: Project, foundation_type: FoundationType, supports: Sequence[str], soil_ref: str
) -> Applied:
    """One foundation under `supports`; for a pad with several columns, one pad under each
    column, in one command (founder, spec 10 step 4)."""
    groups = (
        [(s,) for s in supports]
        if foundation_type == "pad" and len(supports) > 1
        else [tuple(supports)]
    )
    created: list[str] = []
    for group in groups:
        applied = _added(
            project,
            FOUNDATION_PREFIX,
            "foundation",
            Foundation,
            foundation_type=foundation_type,
            supports=group,
            soil_ref=soil_ref,
        )
        project = applied.project
        created.extend(applied.created)
    if len(created) == 1:
        return Applied(project, f"Add foundation {created[0]}", tuple(created))
    return Applied(project, f"Add {len(created)} pads ({', '.join(created)})", tuple(created))


# --- editing elements --------------------------------------------------------------------


def move_column(project: Project, column_id: str, to: Location) -> Applied:
    column = _element(project, column_id)
    if not isinstance(column, Column):
        raise CommandError(f"{column_id} is not a column")
    project, node = node_at(project, to)
    moved = column.model_copy(update={"node": node})
    return Applied(
        without_unused_nodes(_replaced(project, {column_id: moved})), f"Move column {column_id}"
    )


def rotate_columns(project: Project, column_ids: Sequence[str]) -> Applied:
    """Turn every listed column by 90° anticlockwise (R key, Properties button)."""
    if not column_ids:
        raise CommandError("select at least one column")
    turned: dict[str, Element] = {}
    for column_id in dict.fromkeys(column_ids):
        column = _element(project, column_id)
        if not isinstance(column, Column):
            raise CommandError(f"{column_id} is not a column")
        turned[column_id] = column.model_copy(
            update={"angle_deg": quarter_turned(column.angle_deg, 1)}
        )
    who = next(iter(turned)) if len(turned) == 1 else f"{len(turned)} columns"
    return Applied(_replaced(project, turned), f"Rotate {who} 90°")


def set_property(
    project: Project, element_ids: Sequence[str], field: str, value: JsonValue
) -> Applied:
    """Set one field on every listed element (multi-select edit)."""
    if not element_ids:
        raise CommandError("select at least one element")
    if len(set(element_ids)) != len(element_ids):
        raise CommandError("each element may be listed once")
    changed: dict[str, Element] = {}
    for element_id in element_ids:
        element = _element(project, element_id)
        if field not in EDITABLE_FIELDS[element.kind]:
            allowed = ", ".join(sorted(EDITABLE_FIELDS[element.kind]))
            raise CommandError(f"{element_id}: {field} cannot be edited here (allowed: {allowed})")
        if field == "cantilever" and (
            not isinstance(element, Slab) or element.cantilever is None or value is None
        ):
            raise CommandError(
                f"{element_id}: only a cantilever slab's projection and side can be edited"
            )
        try:
            if isinstance(element, Column) and field in ("bars", "link_mm"):
                given = _column_storeys(project, element, field, value)
            elif isinstance(element, Foundation) and field == "bars":
                given = _spaced_bars(project, value)
            else:
                given = _bar_labels(project, value) if field == "bars" else value
        except DesignInputError as error:
            raise CommandError(f"{element_id}: {error}") from error
        data = {**element.model_dump(), field: given}
        try:
            edited = type(element).model_validate(data)
        except ValidationError as error:
            raise CommandError(f"{element_id}: {_message(error)}") from error
        if isinstance(edited, Slab) and field == "slab_type":
            problem = type_problem(element_id, edited.slab_type, slab_panel(project, edited))
            if problem:
                raise CommandError(problem)
        if isinstance(edited, Slab) and field == "edge_overrides":
            changed_project = _replaced(project, {element_id: edited})
            if conflict := override_conflicts(changed_project, edited):
                raise CommandError(conflict)
        changed[element_id] = edited
    who = element_ids[0] if len(element_ids) == 1 else f"{len(element_ids)} elements"
    result = _replaced(project, changed)
    if field == "cantilever":
        for slab in changed.values():
            assert isinstance(slab, Slab)
            found = problems(result, slab, detect_panels(result, slab.storey_id))
            if found:
                raise CommandError(found[0])
    return Applied(result, f"Edit {who}: {field}")


def _bar_labels(project: Project, value: JsonValue) -> JsonValue:
    """Beam bars may be typed: a label per place ("3Y25 / 2Y16"), read with the project's
    bar letter (spec 18 step 4b); a place given as a BarChoice or None is left as it is."""
    if not isinstance(value, dict):
        return value
    letter = project.settings.bar_prefix()
    return {
        place: BarChoice.of(parse_bars(x, letter)).model_dump() if isinstance(x, str) else x
        for place, x in value.items()
    }


def _spaced_bars(project: Project, value: JsonValue) -> JsonValue:
    """Foundation bars each way (spec 22 step 1a): {"x": "Y16 @ 200" | None, "y": …}, a label
    read with the project's bar letter, or the stored form; None for the design's choice."""
    if not isinstance(value, dict):
        return value
    letter = project.settings.bar_prefix()
    pattern = re.compile(rf"\s*{re.escape(letter)}(\d+)\s*@\s*(\d+)\s*")
    read: dict[str, JsonValue] = {}
    for way, x in value.items():
        if isinstance(x, str):
            match = pattern.fullmatch(x)
            if match is None:
                raise DesignInputError(f"{way} bars: give e.g. {letter}16 @ 200, got {x!r}")
            read[way] = {"diameter_mm": float(match[1]), "spacing_mm": float(match[2])}
        else:
            read[way] = x
    return read


def _column_storeys(project: Project, column: Column, field: str, value: JsonValue) -> JsonValue:
    """Column bars and link sizes are per storey (founder, spec 20 step 2): a mapping storey id
    → bars label ("8Y20", read with the project's bar letter) or link size, None for Auto,
    merged into the column's stored values."""
    if not isinstance(value, dict):
        raise DesignInputError(f"give {field} as storey id → value (null for Auto)")
    stored = {i.storey_id: i.model_dump() for i in getattr(column, field)}
    letter = project.settings.bar_prefix()
    for storey, x in value.items():
        if x is None:
            stored.pop(storey, None)
        elif field == "link_mm":
            stored[storey] = {"storey_id": storey, "link_mm": x}
        elif isinstance(x, str):
            bars = parse_bars(x, letter)
            if bars.extra_count or bars.layer2 is not None:
                raise DesignInputError(f"column bars are one size in one ring, got {x!r}")
            stored[storey] = {
                "storey_id": storey,
                "count": bars.count,
                "diameter_mm": bars.diameter_mm,
            }
        else:
            raise DesignInputError(f'column bars on {storey}: give a label such as "8Y20"')
    order = [s.id for s in project.storeys]
    return [stored[k] for k in sorted(stored, key=lambda k: order.index(k) if k in order else -1)]


def preview_delete(project: Project, element_ids: Sequence[str]) -> DeletePreview:
    """What deleting `element_ids` removes: the elements, their dependents and loads."""
    for element_id in element_ids:
        _element(project, element_id)
    if not element_ids:
        raise CommandError("select at least one element")
    asked = set(element_ids)
    dependents = [
        e.id
        for e in project.elements
        if e.id not in asked
        and (
            (isinstance(e, Slab) and asked & set(e.boundary))
            or (isinstance(e, Foundation) and asked & set(e.supports))
        )
    ]
    gone = asked | set(dependents)
    loads = [load.id for load in project.loads.applied if load.target_id in gone]
    return DeletePreview(
        tuple(dict.fromkeys(element_ids)),
        tuple(dependents),
        tuple(loads),
        _left_unsupported(project, gone),
    )


def _left_unsupported(project: Project, gone: set[str]) -> tuple[str, ...]:
    """Warnings for beams and cantilever slabs that stay but would lose their support
    (founder: warn, do not delete them)."""
    after = project.model_copy(
        update={"elements": tuple(e for e in project.elements if e.id not in gone)}
    )
    beams = tuple(
        f"{e.id} will become an unsupported cantilever"
        for e in after.elements
        if isinstance(e, Beam)
        and is_cantilever(after, e)
        and not is_held(after, e)
        and not (is_cantilever(project, e) and not is_held(project, e))
    )
    return beams + tuple(
        f"{e.id} will become an unsupported cantilever slab"
        for e in after.elements
        if isinstance(e, Slab)
        and e.cantilever is not None
        and _has_back_slab(project, e)
        and not _has_back_slab(after, e)
    )


def _has_back_slab(project: Project, slab: Slab) -> bool:
    assert slab.cantilever is not None
    beam = _element(project, slab.boundary[0])
    assert isinstance(beam, Beam)
    panels = detect_panels(project, slab.storey_id)
    return back_slab(project, beam, slab.cantilever.side, panels) is not None


def delete_elements(project: Project, element_ids: Sequence[str]) -> Applied:
    preview = preview_delete(project, element_ids)
    gone = set(preview.elements) | set(preview.dependents)
    loads = project.loads.model_copy(
        update={"applied": tuple(a for a in project.loads.applied if a.id not in preview.loads)}
    )
    changed = project.model_copy(
        update={
            "elements": tuple(e for e in project.elements if e.id not in gone),
            "loads": loads,
            "results": tuple(r for r in project.results if r.element_id not in gone),
            "overrides": tuple(o for o in project.overrides if o.element_id not in gone),
            "drawing_edits": tuple(d for d in project.drawing_edits if d.element_id not in gone),
        }
    )
    what = ", ".join(preview.elements)
    extra = len(preview.dependents)
    label = f"Delete {what}" + (f" (+{extra} dependent{'s' if extra > 1 else ''})" if extra else "")
    return Applied(without_unused_nodes(changed), label)


# --- soils -------------------------------------------------------------------------------


def add_soil(project: Project, fields: dict[str, JsonValue]) -> Applied:
    soil_id = next_id(SOIL_PREFIX, (s.id for s in project.soils))
    soil = _soil({"id": soil_id, **fields})
    changed = project.model_copy(update={"soils": (*project.soils, soil)})
    return Applied(changed, f"Add soil {soil_id}", (soil_id,))


def edit_soil(project: Project, soil_id: str, fields: dict[str, JsonValue]) -> Applied:
    """Change the given fields only; the rest keep their values (spec 10 step 4b)."""
    soils = list(project.soils)
    i = _soil_index(project, soil_id)
    soils[i] = _soil({**soils[i].model_dump(), **fields, "id": soil_id})
    return Applied(project.model_copy(update={"soils": tuple(soils)}), f"Edit soil {soil_id}")


def delete_soil(project: Project, soil_id: str) -> Applied:
    _soil_index(project, soil_id)
    users = [e.id for e in project.elements if isinstance(e, Foundation) and e.soil_ref == soil_id]
    if users:
        raise CommandError(f"soil {soil_id} is used by {', '.join(users)}; change them first")
    soils = tuple(s for s in project.soils if s.id != soil_id)
    return Applied(project.model_copy(update={"soils": soils}), f"Delete soil {soil_id}")


# --- helpers -----------------------------------------------------------------------------


def _element(project: Project, element_id: str) -> Element:
    for e in project.elements:
        if e.id == element_id:
            return e
    raise UnknownIdError(f"no element {element_id}")


def _replaced(project: Project, changed: dict[str, Element]) -> Project:
    elements = tuple(changed.get(e.id, e) for e in project.elements)
    return project.model_copy(update={"elements": elements})


def _soil_index(project: Project, soil_id: str) -> int:
    for i, s in enumerate(project.soils):
        if s.id == soil_id:
            return i
    raise UnknownIdError(f"no soil {soil_id}")


def _soil(data: dict[str, JsonValue]) -> SoilProfile:
    try:
        return SoilProfile.model_validate(data)
    except ValidationError as error:
        raise CommandError(_message(error)) from error


def _message(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" if e["loc"] else str(e["msg"])
        for e in error.errors()
    ).replace("Value error, ", "")
