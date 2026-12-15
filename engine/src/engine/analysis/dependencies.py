"""Dependency graph, input hashes and out-of-date marking (spec 17 step 1, unit 4.6).

Load edges follow the load down: slab → the beam lines of its boundary; a line resting on
another line → that line; a line → the columns and walls holding it; a column or wall →
what it stands on (column or wall at the node, or the beam line under a transfer); a
column or wall → its foundation. A continuous beam line is one node: every beam in it
shares the line's hash.

Design geometry edges point the other way (founder): a supported element is designed with
its supports' sizes (effective span, shear at the face; BS 8110 cl. 3.4.1.2, VERIFY), so a
line takes in the own inputs of the columns, walls and beams holding it, and a slab the own
inputs of its boundary beams and walls. They add own inputs (records and nodes), never
hashes, so the hash graph stays acyclic.

Input hash = SHA-256 of the element's own inputs, the project's design basis and its
upstream hashes. Structural, no analysis run; when in doubt, mark stale: an unresolvable
storey hashes everything on it together, and a cycle hashes the whole model.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from graphlib import TopologicalSorter

from engine.analysis.beam_lines import beam_lines, line_position
from engine.analysis.errors import AnalysisInputError
from engine.model.elements import Beam, Column, Foundation, Slab, Wall
from engine.model.project import ElementResult, Project

Element = Beam | Column | Foundation | Slab | Wall
# Design-only slab inputs (founder, spec 19 step 3b): they change the slab's own design and
# its slab neighbours' (shared top steel, two-way conditions), never the loads the slab passes
# down: slab loads reach their supports by the 45° method, which does not depend on edge
# continuity. If beam loading ever uses BS 8110 Table 3.15 shear coefficients (which depend
# on the edge conditions), edge overrides become load inputs: drop them from here
# (test_edge_overrides_do_not_change_the_load_distribution guards this).
DESIGN_ONLY_SLAB_FIELDS = frozenset({"edge_overrides"})
# A column's per-storey bars and links are its own design inputs (spec 20 step 2): they mark
# the column alone, not what it loads.
DESIGN_ONLY_COLUMN_FIELDS = frozenset({"bars", "link_mm"})
# A column's site boundary side is read by its foundation's design only (spec 22 step 2c).
FOUNDATION_ONLY_COLUMN_FIELDS = frozenset({"boundary_side"})
JsonObject = dict[str, object]


@dataclass(frozen=True)
class DependencyGraph:
    """Nodes: "line:<storey>:<sorted beam ids>", "storey:<id>" (unresolved storey) or an
    element id. Independent of element order."""

    members: Mapping[str, tuple[str, ...]]  # node → the element ids it stands for
    upstream: Mapping[str, frozenset[str]]  # node → nodes whose loads reach it
    own: Mapping[str, JsonObject]  # node → own inputs (with design geometry)
    # node → inputs of its own design only, not passed to what it loads (a slab's neighbours)
    local: Mapping[str, JsonObject] = field(default_factory=dict)

    def order(self) -> tuple[str, ...]:
        """Nodes upstream first (load order), for re-running out-of-date elements."""
        sorter = TopologicalSorter({n: set(up) for n, up in self.upstream.items()})
        return tuple(sorter.static_order())


def dependency_graph(project: Project) -> DependencyGraph:
    elements = {e.id: e for e in project.elements if isinstance(e, Element)}
    nodes = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    order = {s.id: i for i, s in enumerate(project.storeys)}
    heights = {s.id: s.height_mm for s in project.storeys}
    loads_on: dict[str, list[JsonObject]] = defaultdict(list)
    for load in project.loads.applied:
        loads_on[load.target_id].append(load.model_dump(mode="json"))
    soils = {s.id: s.model_dump(mode="json") for s in project.soils}

    def own(e: Element) -> JsonObject:
        """What an element passes down the load path (a slab without its design-only inputs)."""
        design_only = (
            DESIGN_ONLY_SLAB_FIELDS
            if isinstance(e, Slab)
            else DESIGN_ONLY_COLUMN_FIELDS | FOUNDATION_ONLY_COLUMN_FIELDS
            if isinstance(e, Column)
            else None
        )
        record = e.model_dump(mode="json", exclude=set(design_only) if design_only else None)
        data: JsonObject = {"record": record, "loads": loads_on[e.id]}
        if isinstance(e, Beam | Column | Wall):
            data["nodes"] = [nodes[n] for n in _element_nodes(e)]
        if isinstance(e, Column | Wall):
            low, high = sorted((order[e.storey_from], order[e.storey_to]))
            data["heights"] = [heights[s.id] for s in project.storeys[low : high + 1]]
        if isinstance(e, Foundation):
            data["soil"] = soils.get(e.soil_ref)
        return data

    def geometry(e: Element) -> JsonObject:
        """What a supported element's design uses of a support: its record (without a
        column's own design-only inputs) and plan nodes."""
        exclude = (
            set(DESIGN_ONLY_COLUMN_FIELDS | FOUNDATION_ONLY_COLUMN_FIELDS)
            if isinstance(e, Column)
            else None
        )
        data: JsonObject = {"record": e.model_dump(mode="json", exclude=exclude)}
        if isinstance(e, Beam | Column | Wall):
            data["nodes"] = [nodes[n] for n in _element_nodes(e)]
        return data

    members: dict[str, tuple[str, ...]] = {}
    upstream: dict[str, set[str]] = defaultdict(set)
    owns: dict[str, JsonObject] = {}
    node_of: dict[str, str] = {}  # element id → its graph node
    failed: set[str] = set()  # storeys whose beam lines could not be formed
    line_keys: dict[str, dict[str, str]] = {}  # storey → line id → graph node
    for e in elements.values():
        if not isinstance(e, Beam):
            members[e.id], owns[e.id], node_of[e.id] = (e.id,), own(e), e.id

    for storey in project.storeys:
        on_storey = [
            e for e in elements.values() if isinstance(e, Beam) and e.storey_id == storey.id
        ]
        try:
            lines = beam_lines(project, storey.id)
        except AnalysisInputError:
            key = f"storey:{storey.id}"
            failed.add(storey.id)
            everything = sorted(
                _canonical(own(e)) for e in elements.values() if _on_storey(e, storey.id, order)
            )
            members[key], owns[key] = tuple(b.id for b in on_storey), {"storey": everything}
            node_of |= {b.id: key for b in on_storey}
            for e in elements.values():
                if isinstance(e, Column | Wall) and _spans(e, order[storey.id], order):
                    upstream[e.id].add(key)
            continue
        keys = {line.id: _line_key(storey.id, line.id) for line in lines}
        line_keys[storey.id] = keys
        for line in lines:
            key = keys[line.id]
            ids = tuple(b.beam_id for b in line.beams)
            members[key] = ids
            node_of |= {i: key for i in ids}
            held_by: list[JsonObject] = []
            for support in line.supports:
                holder = support.holder
                if holder.kind in ("column", "wall") and holder.element_id in elements:
                    upstream[holder.element_id].add(key)
                    held_by.append(geometry(elements[holder.element_id]))
                elif holder.kind == "beam" and holder.element_id:
                    carrier = keys[holder.element_id]
                    upstream[carrier].add(key)
                    held_by += [geometry(elements[i]) for i in holder.element_id.split("+")]
            owns[key] = {
                "beams": sorted(_canonical(own(elements[i])) for i in ids),
                "supports": sorted(_canonical(h) for h in held_by),
            }

    holders = _holders_at(elements, order)
    slab_by_id = {e.id: e for e in elements.values() if isinstance(e, Slab)}
    detailing = project.settings.slab_detailing.model_dump(mode="json")

    def design_only(s: Slab) -> JsonObject:
        return s.model_dump(mode="json", include=set(DESIGN_ONLY_SLAB_FIELDS))

    # Every slab's own design: its design-only inputs, slab detailing and its neighbours'.
    local: dict[str, JsonObject] = {
        s: {"design": design_only(slab), "detailing": detailing} for s, slab in slab_by_id.items()
    }
    column_detailing = project.settings.column_detailing.model_dump(mode="json")
    foundation_detailing = project.settings.foundation_detailing.model_dump(mode="json")
    for e in elements.values():
        if isinstance(e, Column):
            local[e.id] = {
                "design": e.model_dump(mode="json", include=set(DESIGN_ONLY_COLUMN_FIELDS)),
                "detailing": column_detailing,
            }
        elif isinstance(e, Foundation):
            local[e.id] = {
                "detailing": foundation_detailing,
                "boundary": [getattr(elements.get(s), "boundary_side", None) for s in e.supports],
            }
    # What a column stands on at the base sets its base end condition (spec 22 step 1a,
    # BS 8110 cl. 3.8.1.6.2): the foundation's type, not its size (no cycle: the foundation
    # is downstream of the column through the load).
    base_type = {
        s: e.foundation_type
        for e in elements.values()
        if isinstance(e, Foundation)
        for s in e.supports
    }
    for slab_id, related in _slab_neighbours(elements, nodes).items():
        local[slab_id]["neighbours"] = sorted(
            _canonical(
                {
                    "own": own(slab_by_id[s]),
                    "design": design_only(slab_by_id[s]),
                    "supports": [
                        geometry(elements[b]) for b in slab_by_id[s].boundary if b in elements
                    ],
                }
            )
            for s in related
        )
    for e in elements.values():
        if isinstance(e, Slab):
            owns[e.id]["supports"] = [geometry(elements[b]) for b in e.boundary if b in elements]
            for b in e.boundary:
                if b in node_of:
                    upstream[node_of[b]].add(e.id)
        elif isinstance(e, Foundation):
            for s in e.supports:
                upstream[e.id].add(s)
        elif isinstance(e, Column | Wall):
            for target in _landing(project, e, order, holders, failed, line_keys):
                upstream[target].add(e.id)
            if isinstance(e, Column):
                # Its sub-frame and effective length use the stiffness of what it stands on
                # (spec 20 step 2b); the element above is upstream through the load already.
                owns[e.id]["below"] = [geometry(elements[i]) for i in _below(e, order, holders)]
                owns[e.id]["foundation"] = base_type.get(e.id)
    all_nodes = set(members) | set(upstream)
    upstream_of = {k: frozenset(upstream.get(k, ())) for k in all_nodes}
    return DependencyGraph(members, upstream_of, owns, local)


def input_hashes(project: Project) -> dict[str, str]:
    """Element id → input hash."""
    graph = dependency_graph(project)
    basis = json.dumps(
        [repr(project.settings.shared_basis()), project.loads.selected_types], sort_keys=True
    )
    done: dict[str, str] = {}
    try:
        for node in graph.order():
            parts = [basis, _canonical(graph.own.get(node, {}))]
            parts += sorted(done[u] for u in graph.upstream[node])
            done[node] = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    except Exception:  # a cycle (CycleError) or anything unexpected: mark everything stale
        whole = hashlib.sha256((basis + _canonical(project.model_dump(mode="json"))).encode())
        return {e.id: whole.hexdigest() for e in project.elements}
    hashes = {e: done[node] for node, ids in graph.members.items() for e in ids}
    for node, extra in graph.local.items():  # the element's own design, not passed down
        text = done[node] + "|" + _canonical(extra)
        hashes[node] = hashlib.sha256(text.encode()).hexdigest()
    return hashes


def refresh_status(project: Project) -> tuple[Project, tuple[str, ...]]:
    """Results of a run (`run_status` set: analysed or designed) whose inputs changed become
    out of date; an out-of-date result whose inputs are back to those of its run gets the
    run's status back. Returns the project and the ids that became out of date. Nothing is
    re-run."""
    if not any(r.run_status is not None for r in project.results):
        return project, ()
    hashes = input_hashes(project)
    results: list[ElementResult] = []
    marked: list[str] = []
    for r in project.results:
        current = hashes.get(r.element_id)
        if r.run_status is None or current is None:
            results.append(r)
        elif current != r.input_hash and r.status != "out_of_date":
            results.append(r.model_copy(update={"status": "out_of_date"}))
            marked.append(r.element_id)
        elif current == r.input_hash and r.status == "out_of_date":
            results.append(r.model_copy(update={"status": r.run_status}))
        else:
            results.append(r)
    return project.model_copy(update={"results": tuple(results)}), tuple(marked)


# --- helpers -----------------------------------------------------------------------------


def _line_key(storey_id: str, line_id: str) -> str:
    return f"line:{storey_id}:{'+'.join(sorted(line_id.split('+')))}"


def _canonical(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _element_nodes(e: Beam | Column | Wall) -> tuple[str, ...]:
    if isinstance(e, Beam):
        return (e.start_node, e.end_node)
    return (e.node,) if isinstance(e, Column) else e.polyline


def _spans(e: Column | Wall, index: int, order: Mapping[str, int]) -> bool:
    low, high = sorted((order[e.storey_from], order[e.storey_to]))
    return low <= index <= high


def _on_storey(e: Element, storey_id: str, order: Mapping[str, int]) -> bool:
    if isinstance(e, Beam | Slab):
        return e.storey_id == storey_id
    return isinstance(e, Column | Wall) and _spans(e, order[storey_id], order)


def _holders_at(
    elements: Mapping[str, Element], order: Mapping[str, int]
) -> dict[tuple[int, str], str]:
    """(storey index, node) → the first column, then wall (by id), standing there."""
    found: dict[tuple[int, str], str] = {}
    standing = sorted(
        (x for x in elements.values() if isinstance(x, Column | Wall)),
        key=lambda x: (isinstance(x, Wall), x.id),
    )
    for x in standing:
        low, high = sorted((order[x.storey_from], order[x.storey_to]))
        for index in range(low, high + 1):
            for node in _element_nodes(x):
                found.setdefault((index, node), x.id)
    return found


def _below(
    e: Column, order: Mapping[str, int], holders: Mapping[tuple[int, str], str]
) -> tuple[str, ...]:
    """The column or wall standing under `e` at its node on the storey below, if any."""
    low = min(order[e.storey_from], order[e.storey_to])
    held = holders.get((low - 1, e.node)) if low > 0 else None
    return (held,) if held is not None and held != e.id else ()


def _landing(
    project: Project,
    e: Column | Wall,
    order: Mapping[str, int],
    holders: Mapping[tuple[int, str], str],
    failed: set[str],
    line_keys: Mapping[str, Mapping[str, str]],
) -> Iterable[str]:
    """Graph nodes `e` passes its load to below its lowest storey."""
    low = min(order[e.storey_from], order[e.storey_to])
    if low == 0:
        return
    below = project.storeys[low - 1].id
    for node in _element_nodes(e):
        held = holders.get((low - 1, node))
        if held is not None and held != e.id:
            yield held
            continue
        found = None if below in failed else line_position(project, below, node)
        if found is not None:
            yield line_keys[below][found[0]]
        else:
            yield f"storey:{below}"


# A slab whose plan box is longer than this may be designed one-way (ly/lx > 2, spec 19),
# with margin for skewed panels: when in doubt it is followed (founder: when in doubt, stale).
ONE_WAY_LIKE_RATIO = 1.5


def _slab_neighbours(
    elements: Mapping[str, Element], nodes: Mapping[str, tuple[float, float]]
) -> dict[str, set[str]]:
    """The slabs a slab's design reads (spec 19 step 3): slabs sharing a supporting beam or
    wall with it (edge conditions, shared top steel), through one-way slabs transitively (a
    continuous one-way strip) and the direct neighbours of every slab in that strip."""
    slabs = [e for e in elements.values() if isinstance(e, Slab)]
    by_member: dict[str, list[str]] = defaultdict(list)
    for s in slabs:
        for m in s.boundary:
            by_member[m].append(s.id)
    near = {s.id: {o for m in s.boundary for o in by_member[m] if o != s.id} for s in slabs}
    chained = {s.id for s in slabs if _one_way_like(s, elements, nodes)}
    found: dict[str, set[str]] = {}
    for s in slabs:
        strip, todo = {s.id}, [s.id] if s.id in chained else []
        while todo:
            for o in near[todo.pop()] & chained:
                if o not in strip:
                    strip.add(o)
                    todo.append(o)
        found[s.id] = (strip | {o for x in strip for o in near[x]}) - {s.id}
    return found


def _one_way_like(
    s: Slab, elements: Mapping[str, Element], nodes: Mapping[str, tuple[float, float]]
) -> bool:
    if s.slab_type == "one_way":
        return True
    points = [
        nodes[n]
        for b in s.boundary
        if isinstance(m := elements.get(b), Beam | Wall)
        for n in _element_nodes(m)
    ]
    xs, ys = [x for x, _ in points], [y for _, y in points]
    if not xs:
        return True
    sides = sorted((max(xs) - min(xs), max(ys) - min(ys)))
    return sides[0] <= 0 or sides[1] / sides[0] > ONE_WAY_LIKE_RATIO
