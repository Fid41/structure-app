"""The project model: everything a project file stores (spec 08 §2, architecture §3).

`Project` checks that every id is unique and every reference points at something that
exists. Engineering checks of the model belong to validation/ (spec 12).
"""

import math
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Literal, Self

from pydantic import AwareDatetime, Field, JsonValue, model_validator

import engine
from engine.model.base import Finite, Frozen, Id, Text
from engine.model.elements import Beam, Column, Element, Foundation, Slab, SoilProfile, Wall
from engine.model.geometry import Grid, Node, Storey, stacked_levels_mm
from engine.model.loads import Loads, PointLoad
from engine.model.settings import ProjectSettings
from engine.model.underlays import UnderlayDrawing, UnderlayPlacement, UnderlayView
from engine.units import mm_to_m

# Two nodes this close are one point entered twice (founder rule, unit 3.1; not a code value).
NODE_MERGE_TOLERANCE_mm = 1.0
# Stored storey levels must equal the stacked ones; this only absorbs float round-off.
LEVEL_ROUND_OFF_mm = 1e-6

ElementStatus = Literal["not_designed", "pass", "fail", "out_of_date", "override_fail"]
# Statuses that a change of inputs makes stale (architecture §4); never re-run automatically.
DESIGNED_STATUSES: frozenset[ElementStatus] = frozenset({"pass", "fail", "override_fail"})


class ProjectMeta(Frozen):
    created: AwareDatetime
    modified: AwareDatetime
    app_version: Text


class ElementResult(Frozen):
    """Stored result of one element; `data` holds analysis, design and calc trace (spec 17)."""

    element_id: Id
    status: ElementStatus = "not_designed"
    input_hash: Text = ""
    # The status the last run gave ("not_designed" after an analysis-only run, else pass /
    # fail / override_fail): put back when the inputs return to `input_hash` after being out
    # of date, e.g. on undo (spec 17 steps 1-2). None: never run.
    run_status: ElementStatus | None = None
    data: dict[str, JsonValue] = Field(default_factory=dict)


class Override(Frozen):
    id: Id
    element_id: Id
    field: Text
    value: Finite | Text
    reason: Text
    user: Text
    timestamp: AwareDatetime


class DrawingEdit(Frozen):
    element_id: Id
    edits: dict[str, JsonValue] = Field(default_factory=dict)


class ViewSettings(Frozen):
    """Display choices saved with the project (unit 3.5c). Never part of a design: changing
    them marks nothing out of date."""

    hidden_grid_ids: tuple[Id, ...] = ()
    # Model tree nodes shown expanded (unit 3.5d); None = never set, the default applies.
    tree_expanded: tuple[Text, ...] | None = None
    # Hidden layers and opacity per underlay (spec 11 step 2); missing = the default view.
    underlays: tuple[UnderlayView, ...] = ()


class Project(Frozen):
    meta: ProjectMeta
    settings: ProjectSettings = ProjectSettings()
    grids: tuple[Grid, ...] = ()
    storeys: tuple[Storey, ...] = ()
    nodes: tuple[Node, ...] = ()
    elements: tuple[Element, ...] = ()
    loads: Loads = Loads()
    soils: tuple[SoilProfile, ...] = ()
    results: tuple[ElementResult, ...] = ()
    overrides: tuple[Override, ...] = ()
    drawing_edits: tuple[DrawingEdit, ...] = ()
    # Trace-over drawings (spec 11): reference only, never read by analysis or design.
    underlay_drawings: tuple[UnderlayDrawing, ...] = ()
    underlays: tuple[UnderlayPlacement, ...] = ()
    view: ViewSettings = ViewSettings()

    @model_validator(mode="after")
    def _check_ids_and_references(self) -> Self:
        _unique("grid", (g.id for g in self.grids))
        _unique("storey", (s.id for s in self.storeys))
        _unique("node", (n.id for n in self.nodes))
        _unique("element", (e.id for e in self.elements))
        _unique("soil", (s.id for s in self.soils))
        _unique("load case", (c.id for c in self.loads.cases))
        _unique("load", (a.id for a in self.loads.applied))
        _unique("load preset", (p.id for p in self.loads.library))
        _unique("result", (r.element_id for r in self.results))
        _unique("override", (o.id for o in self.overrides))
        _unique("drawing edit", (d.element_id for d in self.drawing_edits))
        _unique("selected load type", self.loads.selected_types)
        _unique("hidden grid", self.view.hidden_grid_ids)
        _unique("expanded tree node", self.view.tree_expanded or ())
        _known("view settings", "grid", self.view.hidden_grid_ids, (g.id for g in self.grids))

        _unique_names("storey", (s.name for s in self.storeys))
        _levels_stacked(self.settings.base_level_mm, self.storeys)
        _nodes_apart(self.nodes)
        lines = {(g.id, line.label) for g in self.grids for line in g.lines}
        for n in self.nodes:
            refs = [(r.grid_id, r.label) for r in n.grid_lines]
            _unique(f"node {n.id} grid line", (f"{g}/{label}" for g, label in refs))
            _known(
                n.id,
                "grid line",
                (f"{g} {label}" for g, label in refs),
                (f"{g} {label}" for g, label in lines),
            )
        storeys = {s.id for s in self.storeys}
        nodes = {n.id for n in self.nodes}
        elements = {e.id: e for e in self.elements}
        for e in self.elements:
            _known(e.id, "storey", _storey_refs(e), storeys)
            _known(e.id, "node", _node_refs(e), nodes)
            if isinstance(e, Slab):
                supports = {k for k, v in elements.items() if isinstance(v, Beam | Wall)}
                _known(e.id, "beam or wall", e.boundary, supports)
                if e.cantilever is not None:
                    support = elements[e.boundary[0]]
                    if not (isinstance(support, Beam) and support.storey_id == e.storey_id):
                        raise ValueError(
                            f"{e.id}: a cantilever slab needs a beam on storey {e.storey_id}"
                        )
            if isinstance(e, Foundation):
                supports = {k for k, v in elements.items() if isinstance(v, Column | Wall)}
                _known(e.id, "column or wall", e.supports, supports)
                _known(e.id, "soil", (e.soil_ref,), {s.id for s in self.soils})

        # References are known now (checked above).
        _no_duplicate_columns(self.elements, [s.id for s in self.storeys])
        _column_overrides_spanned(self.elements, [s.id for s in self.storeys])
        node_map = {n.id: n for n in self.nodes}
        _no_overlapping_beams(self.elements, node_map)
        _no_overlapping_walls(self.elements, node_map, [s.id for s in self.storeys])
        _no_duplicate_slabs(self.elements)
        _foundation_supports(self.elements, [s.id for s in self.storeys])
        _straps_cross_the_boundary(self)
        _underlays_known(self, storeys, nodes)

        _loads_valid(self, elements, storeys)
        for what, owners in (
            ("result", [r.element_id for r in self.results]),
            ("override", [o.element_id for o in self.overrides]),
            ("drawing edit", [d.element_id for d in self.drawing_edits]),
        ):
            _known(what, "element", owners, elements.keys())
        return self


def _underlays_known(project: "Project", storeys: set[str], nodes: set[str]) -> None:
    """One underlay per storey; every drawing used; views name known layers (spec 11)."""
    _unique("underlay drawing", (d.id for d in project.underlay_drawings))
    _unique("underlay", (u.id for u in project.underlays))
    _unique("underlay view", (v.placement_id for v in project.view.underlays))
    drawings = {d.id: d for d in project.underlay_drawings}
    on_storey: dict[str, str] = {}
    for u in project.underlays:
        _known(u.id, "storey", (u.storey_id,), storeys)
        _known(u.id, "underlay drawing", (u.drawing_id,), drawings)
        _known(u.id, "node", (u.target_node,), nodes)
        if u.storey_id in on_storey:
            raise ValueError(
                f"{u.id}: storey {u.storey_id} already has underlay {on_storey[u.storey_id]}"
                " (one underlay per storey)"
            )
        on_storey[u.storey_id] = u.id
    unused = sorted(set(drawings) - {u.drawing_id for u in project.underlays})
    if unused:
        raise ValueError(f"underlay drawing {', '.join(unused)} is not used by any underlay")
    placements = {u.id: u for u in project.underlays}
    for v in project.view.underlays:
        _known("view settings", "underlay", (v.placement_id,), placements)
        layers = (layer.name for layer in drawings[placements[v.placement_id].drawing_id].layers)
        _known(v.placement_id, "layer", v.hidden_layers, layers)
        _unique(f"{v.placement_id} hidden layer", v.hidden_layers)


def new_project(settings: ProjectSettings, now: datetime) -> Project:
    """An empty project created at `now` (timezone-aware) by this engine version."""
    meta = ProjectMeta(created=now, modified=now, app_version=engine.__version__)
    return Project(meta=meta, settings=settings)


def mark_results_out_of_date(
    project: Project, only: Collection[str] | None = None
) -> tuple[Project, int]:
    """Every result of a run (designed, or analysed only: `run_status` set) becomes
    `out_of_date` (only those of the `only` elements when given); returns the project and
    how many (spec 17 steps 1-2)."""

    def run(r: ElementResult) -> bool:
        return (
            (only is None or r.element_id in only)
            and r.status != "out_of_date"
            and (r.status in DESIGNED_STATUSES or r.run_status is not None)
        )

    results = tuple(
        r.model_copy(update={"status": "out_of_date", "run_status": r.run_status or r.status})
        if run(r)
        else r
        for r in project.results
    )
    return project.model_copy(update={"results": results}), sum(map(run, project.results))


def _levels_stacked(base_level_mm: float, storeys: Sequence[Storey]) -> None:
    """Reject stored levels that differ from base level + the heights below (founder)."""
    expected = stacked_levels_mm(base_level_mm, (s.height_mm for s in storeys))
    for storey, level_mm in zip(storeys, expected, strict=True):
        if not math.isclose(storey.level_mm, level_mm, rel_tol=0, abs_tol=LEVEL_ROUND_OFF_mm):
            raise ValueError(
                f"storey {storey.id}: level {mm_to_m(storey.level_mm):.3f} m does not match"
                f" the base level plus the heights below ({mm_to_m(level_mm):.3f} m)"
            )


def _unique_names(what: str, names: Iterable[str]) -> None:
    repeated = sorted(k for k, n in Counter(names).items() if n > 1)
    if repeated:
        raise ValueError(f"duplicate {what} name: {', '.join(repeated)}")


def _nodes_apart(nodes: Sequence[Node]) -> None:
    """Reject two nodes within `NODE_MERGE_TOLERANCE_mm` of each other (sweep along x)."""
    by_x = sorted(nodes, key=lambda n: n.x_mm)
    for i, a in enumerate(by_x):
        for b in by_x[i + 1 :]:
            if b.x_mm - a.x_mm > NODE_MERGE_TOLERANCE_mm:
                break
            gap_mm = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
            if gap_mm <= NODE_MERGE_TOLERANCE_mm:
                first, second = sorted((a.id, b.id))
                raise ValueError(
                    f"nodes {first} and {second} are {gap_mm:.3g} mm apart"
                    f" (must be more than {NODE_MERGE_TOLERANCE_mm:g} mm)"
                )


def _no_duplicate_columns(elements: Sequence[Element], storey_order: list[str]) -> None:
    """Two columns at one node may not share a storey (spec 10 step 2b, founder)."""
    seen: dict[str, list[tuple[Column, int, int]]] = {}
    for e in elements:
        if not isinstance(e, Column):
            continue
        low, high = sorted((storey_order.index(e.storey_from), storey_order.index(e.storey_to)))
        for other, other_low, other_high in seen.get(e.node, []):
            if low <= other_high and other_low <= high:
                raise ValueError(
                    f"{e.id} duplicates {other.id}: same node {e.node} on overlapping storeys"
                )
        seen.setdefault(e.node, []).append((e, low, high))


def _column_overrides_spanned(elements: Sequence[Element], storey_order: list[str]) -> None:
    """A column's per-storey bars and links name storeys it spans (spec 20 step 2)."""
    for e in elements:
        if not isinstance(e, Column):
            continue
        low, high = sorted((storey_order.index(e.storey_from), storey_order.index(e.storey_to)))
        spanned = set(storey_order[low : high + 1])
        for storey_id in [b.storey_id for b in e.bars] + [k.storey_id for k in e.link_mm]:
            if storey_id not in spanned:
                raise ValueError(f"{e.id} does not span storey {storey_id}")


def _no_overlapping_beams(elements: Sequence[Element], nodes: dict[str, Node]) -> None:
    """Two beams on one storey may not lie on the same line and overlap (spec 10 step 2b,
    founder): the same two nodes, or collinear with a shared length. Meeting end to end is
    allowed. Tolerance: `NODE_MERGE_TOLERANCE_mm` off the line and along it."""
    by_storey: dict[str, list[Beam]] = {}
    for e in elements:
        if isinstance(e, Beam):
            by_storey.setdefault(e.storey_id, []).append(e)
    for storey_id, beams in by_storey.items():
        for i, later in enumerate(beams):
            for earlier in beams[:i]:
                if {later.start_node, later.end_node} == {earlier.start_node, earlier.end_node}:
                    raise ValueError(
                        f"{later.id} duplicates {earlier.id}: same nodes"
                        f" {earlier.start_node}-{earlier.end_node} on storey {storey_id}"
                    )
                first = (earlier.start_node, earlier.end_node)
                second = (later.start_node, later.end_node)
                if collinear_overlap_mm(first, second, nodes) > NODE_MERGE_TOLERANCE_mm:
                    raise ValueError(
                        f"{later.id} overlaps {earlier.id} on storey {storey_id}"
                        " (collinear beams sharing a length)"
                    )


def collinear_overlap_mm(
    first: tuple[str, str], second: tuple[str, str], nodes: dict[str, Node]
) -> float:
    """Shared length of two node-to-node segments on one line (0 when not on one line)."""
    a, b = nodes[first[0]], nodes[first[1]]
    length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
    ux, uy = (b.x_mm - a.x_mm) / length, (b.y_mm - a.y_mm) / length
    along: list[float] = []
    for n in (nodes[second[0]], nodes[second[1]]):
        dx, dy = n.x_mm - a.x_mm, n.y_mm - a.y_mm
        if abs(dx * uy - dy * ux) > NODE_MERGE_TOLERANCE_mm:
            return 0.0  # off the first segment's line
        along.append(dx * ux + dy * uy)
    return min(length, max(along)) - max(0.0, min(along))


def _no_overlapping_walls(
    elements: Sequence[Element], nodes: dict[str, Node], storey_order: list[str]
) -> None:
    """Wall segments on overlapping storeys may not lie on one line and share a length
    (unit 3.7, as beams); meeting end to end is allowed. Covers one wall doubling back."""
    segments: list[tuple[Wall, int, int, tuple[str, str]]] = []
    for e in elements:
        if not isinstance(e, Wall):
            continue
        low, high = sorted((storey_order.index(e.storey_from), storey_order.index(e.storey_to)))
        for i, pair in enumerate(zip(e.polyline, e.polyline[1:], strict=False)):
            for other, other_low, other_high, other_pair in segments:
                if low > other_high or other_low > high:
                    continue
                if set(pair) == set(other_pair) or (
                    collinear_overlap_mm(other_pair, pair, nodes) > NODE_MERGE_TOLERANCE_mm
                ):
                    if other is e:
                        raise ValueError(
                            f"{e.id} doubles back on itself (segment {i + 1},"
                            f" nodes {pair[0]}-{pair[1]})"
                        )
                    raise ValueError(
                        f"{e.id} overlaps {other.id} (collinear walls sharing a length"
                        " on overlapping storeys)"
                    )
            segments.append((e, low, high, pair))


def _no_duplicate_slabs(elements: Sequence[Element]) -> None:
    """One slab per boundary on a storey, one cantilever slab per side of a beam (unit 3.7)."""
    seen: dict[tuple[str, frozenset[str], str | None], str] = {}
    for e in elements:
        if isinstance(e, Slab):
            side = None if e.cantilever is None else e.cantilever.side
            key = (e.storey_id, frozenset(e.boundary), side)
            if key in seen:
                where = "boundary" if side is None else f"side of {e.boundary[0]}"
                raise ValueError(
                    f"{e.id} duplicates {seen[key]}: same {where} on storey {e.storey_id}"
                )
            seen[key] = e.id


STRAP_ANGLE_TOLERANCE_deg = 10.0  # practice (founder, spec 22 step 2c), VERIFY
# Supports each foundation type takes (spec 10 step 4, founder): (kind, how many; None = any).
FOUNDATION_SUPPORTS: dict[str, tuple[type[Column] | type[Wall], int | None, str]] = {
    "pad": (Column, 1, "a pad sits under one column"),
    "combined": (Column, 2, "a combined footing sits under two columns"),
    "strip": (Wall, None, "a strip footing sits under walls"),
    "strap": (Column, 2, "a strap footing sits under a boundary column and an interior column"),
}


def _foundation_supports(elements: Sequence[Element], storey_order: list[str]) -> None:
    """Each foundation has the supports its type takes; every support reaches the lowest
    storey (one end of its storey range is the lowest, as storeys stack upwards) and sits
    on one foundation only (spec 10 step 4, founder)."""
    by_id = {e.id: e for e in elements}
    taken: dict[str, str] = {}
    lowest = storey_order[0] if storey_order else None
    for e in elements:
        if not isinstance(e, Foundation):
            continue
        repeated = sorted(k for k, n in Counter(e.supports).items() if n > 1)
        if repeated:
            raise ValueError(f"{e.id}: {', '.join(repeated)} listed more than once")
        kind, count, rule = FOUNDATION_SUPPORTS[e.foundation_type]
        wrong = [s for s in e.supports if not isinstance(by_id[s], kind)]
        if wrong:
            raise ValueError(f"{e.id}: {rule}, not {', '.join(wrong)}")
        if count is not None and len(e.supports) != count:
            raise ValueError(f"{e.id}: {rule} (got {len(e.supports)}: {', '.join(e.supports)})")
        for support_id in e.supports:
            support = by_id[support_id]
            assert isinstance(support, Column | Wall)
            if lowest not in (support.storey_from, support.storey_to):
                raise ValueError(
                    f"{e.id}: {support_id} does not reach the lowest storey ({lowest});"
                    " foundations go under supports at the lowest storey"
                )
            if support_id in taken:
                raise ValueError(
                    f"{e.id}: {support_id} already sits on {taken[support_id]}"
                    " (one foundation per column or wall)"
                )
            taken[support_id] = e.id


STRAP_ONLY_FIELDS = ("strap_beam", "interior_size", "interior_bars")


def _straps_cross_the_boundary(project: "Project") -> None:
    """A strap's first column is on a site boundary and the strap runs from it inward, within
    `STRAP_ANGLE_TOLERANCE_deg` of the boundary normal (spec 22 step 2c)."""
    by_id = {e.id: e for e in project.elements}
    for e in project.elements:
        if not isinstance(e, Foundation):
            continue
        if e.foundation_type != "strap":
            extra = [n for n in STRAP_ONLY_FIELDS if getattr(e, n) is not None]
            if extra:
                raise ValueError(f"{e.id}: {extra[0]} applies to strap footings only")
            continue
        first, second = (by_id[s] for s in e.supports)
        assert isinstance(first, Column) and isinstance(second, Column)
        if first.boundary_side is None:
            raise ValueError(f"{e.id}: a strap footing needs {first.id} at a site boundary")
        inward = boundary_normal(project, first)
        a, b = (next(n for n in project.nodes if n.id == c.node) for c in (first, second))
        dx, dy = b.x_mm - a.x_mm, b.y_mm - a.y_mm
        angle = math.degrees(
            math.atan2(dx * inward[1] - dy * inward[0], dx * inward[0] + dy * inward[1])
        )
        if abs(angle) > STRAP_ANGLE_TOLERANCE_deg:
            raise ValueError(
                f"{e.id}: the strap from {first.id} to {second.id} must run away from the "
                f"boundary ({first.boundary_side}), within {STRAP_ANGLE_TOLERANCE_deg:g}° of its "
                f"normal (got {abs(angle):.1f}°)"
            )


def grid_angle_deg(project: "Project", node_id: str) -> float:
    """The angle of the grid the node lies on: the grid with the most lines through the
    node (an intersection beats a single line), the first on a tie; 0 off every grid."""
    node = next(n for n in project.nodes if n.id == node_id)
    grids = {g.id: g for g in project.grids}
    counts = Counter(ref.grid_id for ref in node.grid_lines if ref.grid_id in grids)
    if not counts:
        return 0.0
    return grids[max(counts, key=lambda g: counts[g])].angle_deg


def boundary_normal(project: "Project", column: Column) -> tuple[float, float]:
    """Unit plan vector pointing away from the column's site boundary (inward), from its
    side in the plan axes of the column's grid."""
    side = column.boundary_side or "+x"
    angle = math.radians(grid_angle_deg(project, column.node))
    ux, uy = (
        (math.cos(angle), math.sin(angle))
        if side[1] == "x"
        else (-math.sin(angle), math.cos(angle))
    )
    sign = -1.0 if side[0] == "+" else 1.0
    return sign * ux, sign * uy


def _storey_refs(e: Element) -> tuple[str, ...]:
    if isinstance(e, Slab | Beam):
        return (e.storey_id,)
    if isinstance(e, Column | Wall):
        return (e.storey_from, e.storey_to)
    return ()


def _node_refs(e: Element) -> tuple[str, ...]:
    if isinstance(e, Beam):
        return (e.start_node, e.end_node)
    if isinstance(e, Column):
        return (e.node,)
    if isinstance(e, Wall):
        return e.polyline
    return ()


def _unique(what: str, ids: Iterable[str]) -> None:
    repeated = sorted(k for k, n in Counter(ids).items() if n > 1)
    if repeated:
        raise ValueError(f"duplicate {what} id: {', '.join(repeated)}")


def _known(owner: str, what: str, refs: Iterable[str], known: Iterable[str]) -> None:
    missing = sorted(set(refs) - set(known))
    if missing:
        raise ValueError(f"{owner}: unknown {what} {', '.join(missing)}")


def revalidated(project: Project) -> Project:
    """Run every model check again on a project built with `model_copy` (which skips them)."""
    return Project.model_validate(project.model_dump())


_LOAD_TARGETS = {
    "area": (Slab,),
    "line": (Beam, Wall, Slab),
    "point": (Beam, Column, Slab),
}
POINT_LOAD_TOLERANCE_mm = NODE_MERGE_TOLERANCE_mm  # a point load at the beam end is on it


def _loads_valid(project: "Project", elements: dict[str, Element], storeys: set[str]) -> None:
    """Applied loads point at known cases, presets and elements of the right kind; their
    load type is selected; a beam point load lies on the beam; a column load's storey is one
    the column spans (spec 14 step 1b)."""
    loads = project.loads
    cases = {c.id: c for c in loads.cases}
    presets = {p.id for p in loads.library}
    nodes = {n.id: n for n in project.nodes}
    order = [s.id for s in project.storeys]
    for load in loads.applied:
        _known(load.id, "load case", (load.case_id,), cases.keys())
        _known(load.id, "element", (load.target_id,), elements.keys())
        if load.preset_id is not None:
            _known(load.id, "load preset", (load.preset_id,), presets)
        case_type = cases[load.case_id].load_type
        if case_type not in loads.selected_types:
            raise ValueError(f"{load.id}: load type {case_type} is not selected")
        target = elements[load.target_id]
        if not isinstance(target, _LOAD_TARGETS[load.kind]):
            raise ValueError(f"{load.id}: a {load.kind} load cannot go on {target.id}")
        if isinstance(load, PointLoad):
            _point_load_fits(load, target, nodes, order, storeys)


def _point_load_fits(
    point: PointLoad, target: Element, nodes: dict[str, Node], order: list[str], storeys: set[str]
) -> None:
    if isinstance(target, Beam) and point.position_mm is not None:
        a, b = nodes[target.start_node], nodes[target.end_node]
        length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
        if point.position_mm > length + POINT_LOAD_TOLERANCE_mm:
            raise ValueError(
                f"{point.id}: position {point.position_mm:g} mm is past the end of "
                f"{target.id} ({length:g} mm long)"
            )
    if point.storey_id is not None:
        _known(point.id, "storey", (point.storey_id,), storeys)
        if isinstance(target, Column):
            low, high = sorted((order.index(target.storey_from), order.index(target.storey_to)))
            if not low <= order.index(point.storey_id) <= high:
                raise ValueError(f"{point.id}: {target.id} is not on storey {point.storey_id}")
