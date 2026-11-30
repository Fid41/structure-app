"""Warnings (spec 12 step 1): beams along walls, large spans, tall buildings without walls,
soil depths. Thresholds are practice values (founder, decisions log), not code values: a
length is over its limit only when it is longer (10.000 m passes, 10.001 m does not).
Modelling rules: no code clause."""

import math
from itertools import pairwise

from engine.analysis.beam_lines import crossings
from engine.model.elements import Beam, Foundation, Slab, Wall
from engine.model.project import NODE_MERGE_TOLERANCE_mm, collinear_overlap_mm
from engine.validation.cantilevers import is_cantilever
from engine.validation.issues import Context, Issue, element_keys, metres_text

BEAM_SPAN_MAX_mm = 10_000.0
SLAB_SHORT_SPAN_MAX_mm = {"two_way": 7_500.0, "one_way": 6_000.0}
CANTILEVER_BEAM_MAX_mm = 3_000.0
CANTILEVER_SLAB_MAX_mm = 2_000.0
TALL_BUILDING_STOREYS = 5  # more storeys than this with no walls or cores: warn
_ROUND_mm = 6  # float noise below 1 nm is ignored in the length comparisons


def _over(length_mm: float, limit_mm: float) -> bool:
    return round(length_mm, _ROUND_mm) > limit_mm


def beam_along_wall(ctx: Context) -> list[Issue]:
    issues: list[Issue] = []
    for beam in ctx.of(Beam):
        assert isinstance(beam, Beam)
        for wall in ctx.walls_on(beam.storey_id):
            segments = pairwise(wall.polyline)
            if any(
                collinear_overlap_mm((beam.start_node, beam.end_node), s, ctx.nodes)
                > NODE_MERGE_TOLERANCE_mm
                for s in segments
            ):
                issues.append(
                    Issue(
                        "BEAM_ALONG_WALL",
                        "warning",
                        element_keys(beam.id, wall.id),
                        beam.storey_id,
                        f"{beam.id} runs along {wall.id}: load path ambiguous",
                        f"Delete {beam.id} or {wall.id}, or move one off the other.",
                        extent=ctx.extent([beam.id, wall.id]),
                    )
                )
    return issues


def crossing_beams(ctx: Context) -> list[Issue]:
    """Two beam lines through one node with no column or wall: analysed as independent
    (founder, spec 15 step 2)."""
    return [
        Issue(
            "CROSSING_BEAMS_NO_SUPPORT",
            "warning",
            element_keys(a, b),
            storey.id,
            f"{a} and {b} cross at {node} with no column: analysed as independent; "
            "check deflection compatibility",
            f"Add a column at {node}, or end one beam on the other.",
            extent=ctx.extent([a, b]),
        )
        for storey in ctx.project.storeys
        for a, b, node in crossings(ctx.project, storey.id)
    ]


def _length(ctx: Context, start_id: str, end_id: str) -> float:
    p, q = ctx.nodes[start_id], ctx.nodes[end_id]
    return math.hypot(q.x_mm - p.x_mm, q.y_mm - p.y_mm)


def _beam_span_mm(ctx: Context, beam: Beam) -> float:
    """The longest stretch between supports along the beam: its ends and every column or
    wall node lying on it on its storey."""
    a, b = ctx.nodes[beam.start_node], ctx.nodes[beam.end_node]
    length = _length(ctx, beam.start_node, beam.end_node)
    ux, uy = (b.x_mm - a.x_mm) / length, (b.y_mm - a.y_mm) / length
    stations = {0.0, length}
    support_nodes = [c.node for c in ctx.columns_on(beam.storey_id)] + [
        n for w in ctx.walls_on(beam.storey_id) for n in w.polyline
    ]
    for node_id in support_nodes:
        n = ctx.nodes[node_id]
        dx, dy = n.x_mm - a.x_mm, n.y_mm - a.y_mm
        along = dx * ux + dy * uy
        if abs(dx * uy - dy * ux) <= NODE_MERGE_TOLERANCE_mm and 0 < along < length:
            stations.add(along)
    ordered = sorted(stations)
    return max(q - p for p, q in pairwise(ordered))


def large_spans(ctx: Context) -> list[Issue]:
    issues: list[Issue] = []

    def warn(element_id: str, storey_id: str, what: str, length_mm: float, limit_mm: float) -> None:
        issues.append(
            Issue(
                "LARGE_SPAN",
                "warning",
                element_keys(element_id),
                storey_id,
                f"{element_id} {what} {metres_text(length_mm)} (over {metres_text(limit_mm)})",
                "Check the span; add a column or a beam to shorten it.",
                extent=ctx.extent([element_id]),
            )
        )

    for beam in ctx.of(Beam):
        assert isinstance(beam, Beam)
        if is_cantilever(ctx.project, beam):
            length = _length(ctx, beam.start_node, beam.end_node)
            if _over(length, CANTILEVER_BEAM_MAX_mm):
                warn(beam.id, beam.storey_id, "cantilevers", length, CANTILEVER_BEAM_MAX_mm)
            continue
        span = _beam_span_mm(ctx, beam)
        if _over(span, BEAM_SPAN_MAX_mm):
            warn(beam.id, beam.storey_id, "spans", span, BEAM_SPAN_MAX_mm)
    for slab in ctx.of(Slab):
        assert isinstance(slab, Slab)
        if slab.cantilever is not None:
            projection = slab.cantilever.projection_mm
            if _over(projection, CANTILEVER_SLAB_MAX_mm):
                warn(slab.id, slab.storey_id, "cantilevers", projection, CANTILEVER_SLAB_MAX_mm)
            continue
        limit = SLAB_SHORT_SPAN_MAX_mm.get(slab.slab_type)
        panel = next(
            (p for p in ctx.panels(slab.storey_id) if p.member_set == frozenset(slab.boundary)),
            None,
        )
        if limit is None or panel is None or panel.lx_mm is None:
            continue  # irregular or broken: the slab rules report it
        if _over(panel.lx_mm, limit):
            what = f"has a {slab.slab_type.replace('_', '-')} short span of"
            warn(slab.id, slab.storey_id, what, panel.lx_mm, limit)
    return issues


def tall_without_walls(ctx: Context) -> list[Issue]:
    count = len(ctx.project.storeys)
    if count <= TALL_BUILDING_STOREYS or ctx.of(Wall):
        return []
    return [
        Issue(
            "TALL_NO_WALLS",
            "warning",
            (),
            None,
            f"{count} storeys and no shear walls or cores (over {TALL_BUILDING_STOREYS} storeys)",
            "Add shear walls or cores to resist wind (spec 16).",
        )
    ]


def soil_depths(ctx: Context) -> list[Issue]:
    """Groundwater above the founding depth; a soil used by a foundation with no founding
    depth. Both amber (founder)."""
    users: dict[str, list[str]] = {}
    for f in ctx.of(Foundation):
        assert isinstance(f, Foundation)
        users.setdefault(f.soil_ref, []).append(f.id)
    lowest = ctx.lowest_storey_id()
    issues: list[Issue] = []
    for soil in ctx.project.soils:
        used = users.get(soil.id, [])
        keys = (f"soil:{soil.id}", *element_keys(*used))
        founding, water = soil.founding_depth_mm, soil.groundwater_depth_mm
        if founding is None and used:
            issues.append(
                Issue(
                    "SOIL_NO_FOUNDING_DEPTH",
                    "warning",
                    keys,
                    lowest,
                    f"{soil.id} is used by {', '.join(used)} but has no founding depth",
                    f"Enter the founding depth of {soil.id} (Soils page).",
                    extent=ctx.extent(used),
                )
            )
        if founding is not None and water is not None and water < founding:
            issues.append(
                Issue(
                    "GROUNDWATER_ABOVE_FOUNDING",
                    "warning",
                    keys,
                    lowest,
                    f"{soil.id}: groundwater at {metres_text(water)} is above the founding"
                    f" depth {metres_text(founding)}",
                    "Check the founding depth, and allow for groundwater in the foundation design.",
                    extent=ctx.extent(used),
                )
            )
    return issues
