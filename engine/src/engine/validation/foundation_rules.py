"""Designed pads too close (spec 22 step 1e, founder): amber warnings after design, read from
the stored pad sizes. Footprints that overlap, or whose clear gap is below the foundation
detailing setting (practice value, default 300 mm), suggest a combined footing. Practice
values, no code clause."""

import math
from collections.abc import Sequence
from itertools import combinations, pairwise

from pydantic import JsonValue

from engine.model.cantilever_slabs import polygons_overlap
from engine.model.elements import Column, Foundation
from engine.model.footing_commands import combine_refusal, strap_refusal
from engine.model.foundation_geometry import foundation_plans
from engine.model.grid_geometry import Point
from engine.validation.issues import Context, Issue, IssueAction, element_keys

FIX = "Use a combined footing for the two columns, or move them apart."


def _segment_distance(p: Point, a: Point, end: Point) -> float:
    dx, dy = end.x_mm - a.x_mm, end.y_mm - a.y_mm
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else ((p.x_mm - a.x_mm) * dx + (p.y_mm - a.y_mm) * dy) / length2
    t = min(1.0, max(0.0, t))
    return math.hypot(p.x_mm - a.x_mm - t * dx, p.y_mm - a.y_mm - t * dy)


def _gap_mm(first: Sequence[Point], second: Sequence[Point]) -> float:
    """Clear distance between two convex outlines that do not overlap."""

    def edges(poly: Sequence[Point]) -> list[tuple[Point, Point]]:
        return list(pairwise([*poly, poly[0]]))

    return min(
        min(_segment_distance(p, a, b) for p in first for a, b in edges(second)),
        min(_segment_distance(p, a, b) for p in second for a, b in edges(first)),
    )


def pads_too_close(ctx: Context) -> list[Issue]:
    sized = [p for p in foundation_plans(ctx.project) if p.size_mm is not None]
    limit = ctx.project.settings.foundation_detailing.min_gap_mm
    issues: list[Issue] = []
    for one, other in combinations(sized, 2):
        a, b = one.outlines[0], other.outlines[0]
        ids = (one.foundation.id, other.foundation.id)
        keys = (*element_keys(ids[0]), *element_keys(ids[1]))
        if polygons_overlap(a, b):
            length, width, _ = one.size_mm or (0.0, 0.0, 0.0)
            message = (
                f"{ids[0]} ({length:g} × {width:g}) overlaps {ids[1]}: consider a combined footing"
            )
            rule = "FOOTING_OVERLAP"
        else:
            gap = _gap_mm(a, b)
            if gap >= limit:
                continue
            message = f"{ids[0]} and {ids[1]} are {gap:.0f} mm apart: consider a combined footing"
            rule = "FOOTING_TOO_CLOSE"
        command: dict[str, JsonValue] = {"type": "combine_pads", "ids": list(ids)}
        action = IssueAction(
            f"Use a combined footing for {ids[0]} + {ids[1]}",
            command,
            combine_refusal(ctx.project, ids),
        )
        issues.append(
            Issue(
                rule,
                "warning",
                keys,
                one.storey_id,
                message,
                FIX,
                extent=ctx.extent(ids),
                action=action,
            )
        )
    return issues


BOUNDARY_FIX = "Use a strap footing (boundary column first) or a combined footing."


def boundary_column_on_pad(ctx: Context) -> list[Issue]:
    """A column at a site boundary on a plain pad (spec 22 step 2c): the pad would be
    eccentric; eccentric single pads are not designed in v1."""
    columns = {e.id: e for e in ctx.project.elements if isinstance(e, Column)}
    lowest = ctx.project.storeys[0].id if ctx.project.storeys else None
    issues: list[Issue] = []
    for f in ctx.project.elements:
        if not isinstance(f, Foundation) or f.foundation_type != "pad":
            continue
        column = columns.get(f.supports[0])
        if column is None or column.boundary_side is None:
            continue
        message = f"{column.id} is at the site boundary: use a strap or combined footing"
        keys = (*element_keys(f.id), *element_keys(column.id))
        issues.append(
            Issue(
                "BOUNDARY_COLUMN_ON_PAD",
                "warning",
                keys,
                lowest,
                message,
                BOUNDARY_FIX,
                extent=ctx.extent((f.id,)),
                action=IssueAction(
                    "Use a strap footing",
                    {"type": "use_strap", "id": f.id},
                    strap_refusal(ctx.project, f.id),
                ),
            )
        )
    return issues
