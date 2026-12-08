"""Edge conditions of rectangular slab panels (spec 19 step 2, founder).

A side is continuous where slabs on the other side cover its whole length, discontinuous
where nothing does (edge of the floor, an opening, a cantilever slab: founder), and partly
continuous where they cover part of it: designed as discontinuous with a warning. The
engineer may override a side through any beam or wall on it (`Slab.edge_overrides`).
Sides are the panel polygon's, anticlockwise; the shorter pair are the short edges.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from engine.codes.shared.two_way_coefficients import PANEL_CASES, panel_case_name
from engine.model.elements import Beam, EdgeCondition, Slab, Wall
from engine.model.grid_geometry import Point
from engine.model.panels import Panel, detect_panels, slab_panel
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project

Detected = Literal["continuous", "partly continuous", "discontinuous"]


@dataclass(frozen=True)
class SlabEdge:
    start: Point
    end: Point
    length_mm: float
    is_short: bool
    members: tuple[str, ...]  # beams and walls along the side
    detected: Detected
    condition: EdgeCondition  # what the design uses
    overridden: bool
    reason: str
    # slabs across the side and the length of it each covers (mm), for the design (step 3)
    across: tuple[tuple[str, float], ...] = ()


def _interval(p: Point, q: Point, seg_start: Point, seg_end: Point) -> tuple[float, float] | None:
    """The part of side p→q that segment seg_start-seg_end lies along (distances along the side), or
    None where the segment is not on the side's line within the node tolerance."""
    length = math.dist((p.x_mm, p.y_mm), (q.x_mm, q.y_mm))
    ux, uy = (q.x_mm - p.x_mm) / length, (q.y_mm - p.y_mm) / length

    def along_off(r: Point) -> tuple[float, float]:
        dx, dy = r.x_mm - p.x_mm, r.y_mm - p.y_mm
        return dx * ux + dy * uy, abs(dx * uy - dy * ux)

    (ta, oa), (tb, ob) = along_off(seg_start), along_off(seg_end)
    if max(oa, ob) > NODE_MERGE_TOLERANCE_mm:
        return None
    lo, hi = max(min(ta, tb), 0.0), min(max(ta, tb), length)
    return (lo, hi) if hi - lo > NODE_MERGE_TOLERANCE_mm else None


def _covered_mm(intervals: Sequence[tuple[float, float]]) -> float:
    total, reach = 0.0, -math.inf
    for lo, hi in sorted(intervals):
        if hi > reach:
            total += hi - max(lo, reach)
            reach = hi
    return total


def _member_segments(project: Project, storey_id: str) -> dict[str, list[tuple[Point, Point]]]:
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    found: dict[str, list[tuple[Point, Point]]] = {}
    for e in project.elements:
        if isinstance(e, Beam) and e.storey_id == storey_id:
            found[e.id] = [(nodes[e.start_node], nodes[e.end_node])]
        elif isinstance(e, Wall):
            pairs = zip(e.polyline, e.polyline[1:], strict=False)
            found[e.id] = [(nodes[a], nodes[b]) for a, b in pairs]
    return found


def panel_case(edges: Sequence[SlabEdge]) -> str:
    """The Table 3.14 type of panel from the conditions the design uses."""
    short = sum(e.condition == "discontinuous" for e in edges if e.is_short)
    long_ = sum(e.condition == "discontinuous" for e in edges if not e.is_short)
    return panel_case_name(short, long_)


def panel_case_text(edges: Sequence[SlabEdge]) -> str:
    """The panel case as shown: "Case 4 — two adjacent edges discontinuous" (PANEL_CASES
    order: Table 3.14 rows)."""
    case = panel_case(edges)
    return f"Case {PANEL_CASES.index(case) + 1} — {case}"


def storey_slab_edges(project: Project, storey_id: str) -> dict[str, tuple[SlabEdge, ...]]:
    """The four edges of every slab on the storey that sits in a rectangular panel
    (cantilever slabs, broken and irregular panels have none)."""
    panels = detect_panels(project, storey_id)
    slabs = [e for e in project.elements if isinstance(e, Slab) and e.storey_id == storey_id]
    placed = {
        s.id: p
        for s in slabs
        if s.cantilever is None and (p := slab_panel(project, s, panels)) is not None
    }
    cantilevers = {s.boundary[0]: s.id for s in slabs if s.cantilever is not None}
    segments = _member_segments(project, storey_id)
    return {
        s.id: _edges(s, placed[s.id], placed, cantilevers, segments)
        for s in slabs
        if s.id in placed and placed[s.id].shape == "rectangular"
    }


def _edges(
    slab: Slab,
    panel: Panel,
    placed: dict[str, Panel],
    cantilevers: dict[str, str],
    segments: dict[str, list[tuple[Point, Point]]],
) -> tuple[SlabEdge, ...]:
    corners = panel.polygon
    sides = [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
    lengths = [math.dist((p.x_mm, p.y_mm), (q.x_mm, q.y_mm)) for p, q in sides]
    short_pair = (0, 2) if lengths[0] <= lengths[1] else (1, 3)
    overrides = {o.member_id: o.condition for o in slab.edge_overrides}
    edges: list[SlabEdge] = []
    for i, (p, q) in enumerate(sides):
        members = tuple(
            m for m in panel.members if any(_interval(p, q, a, b) for a, b in segments.get(m, []))
        )
        across: list[tuple[str, float]] = []
        spans: list[tuple[float, float]] = []
        for other_id, other in placed.items():
            if other_id == slab.id:
                continue
            ring = other.polygon
            found = [
                x
                for k in range(len(ring))
                if (x := _interval(p, q, ring[k], ring[(k + 1) % len(ring)]))
            ]
            if found:
                across.append((other_id, _covered_mm(found)))
                spans += found
        covered = _covered_mm(spans)
        if covered >= lengths[i] - NODE_MERGE_TOLERANCE_mm:
            detected: Detected = "continuous"
            reason = f"slab {', '.join(a for a, _ in across)} across"
        elif covered > 0:
            detected = "partly continuous"
            names = ", ".join(a for a, _ in across)
            reason = (
                f"slab {names} covers {covered:.0f} of {lengths[i]:.0f} mm: "
                "designed as discontinuous"
            )
        else:
            detected = "discontinuous"
            cantilever = [cantilevers[m] for m in members if m in cantilevers]
            reason = (
                f"cantilever slab {', '.join(cantilever)} across: designed as discontinuous"
                if cantilever
                else "no slab across"
            )
        chosen = next((overrides[m] for m in members if m in overrides), None)
        condition: EdgeCondition = chosen or (
            "continuous" if detected == "continuous" else "discontinuous"
        )
        if chosen:
            reason = f"{reason}; set {chosen} by the engineer"
        edges.append(
            SlabEdge(
                p,
                q,
                lengths[i],
                i in short_pair,
                members,
                detected,
                condition,
                chosen is not None,
                reason,
                tuple(across),
            )
        )
    return tuple(edges)


def override_conflicts(project: Project, slab: Slab) -> str | None:
    """A message where two overrides on one side of the slab disagree, else None."""
    edges = storey_slab_edges(project, slab.storey_id).get(slab.id, ())
    overrides = {o.member_id: o.condition for o in slab.edge_overrides}
    for edge in edges:
        given = {m: overrides[m] for m in edge.members if m in overrides}
        if len(set(given.values())) > 1:
            listed = ", ".join(f"{m} {c}" for m, c in given.items())
            return f"{slab.id}: one side has differing edge overrides ({listed})"
    return None
