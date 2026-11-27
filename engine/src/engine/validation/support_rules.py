"""Support rules (spec 12 step 1): what holds each beam end, what each column or wall stands
on, and the foundations at the lowest storey. Modelling rules: no code clause.

Storey convention: a storey's beams carry what stands on the next storey up, so a column or
wall starting on storey i stands on the columns, walls and beams of storey i - 1.
"""

import math
from collections.abc import Iterator
from itertools import pairwise

from engine.model.elements import Beam, Column, Foundation, Wall
from engine.model.geometry import Node
from engine.model.project import NODE_MERGE_TOLERANCE_mm
from engine.validation.cantilevers import is_cantilever, is_held, unsupported_message
from engine.validation.issues import Context, Issue, element_keys

# Practice value (founder, decisions log): a column this close to one below, but not on its
# node, is misaligned; further away it is a transfer column or stands on nothing.
STACK_MISALIGNMENT_MAX_mm = 150.0


def _distance_to_segment(p: Node, start: Node, end: Node) -> tuple[float, float]:
    """Distance from p to segment start-end and where along it (0..1) the nearest point is."""
    dx, dy = end.x_mm - start.x_mm, end.y_mm - start.y_mm
    length2 = dx * dx + dy * dy
    t = ((p.x_mm - start.x_mm) * dx + (p.y_mm - start.y_mm) * dy) / length2
    t = min(1.0, max(0.0, t))
    return math.hypot(start.x_mm + t * dx - p.x_mm, start.y_mm + t * dy - p.y_mm), t


def _on_segment(ctx: Context, node: Node, start_id: str, end_id: str, *, inside: bool) -> bool:
    """`node` lies on segment start-end (within 1 mm); `inside`: not at either end."""
    start, end = ctx.nodes[start_id], ctx.nodes[end_id]
    distance, t = _distance_to_segment(node, start, end)
    if distance > NODE_MERGE_TOLERANCE_mm:
        return False
    if not inside:
        return True
    length = math.hypot(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
    return NODE_MERGE_TOLERANCE_mm < t * length < length - NODE_MERGE_TOLERANCE_mm


def _wall_segments(wall: Wall) -> Iterator[tuple[str, str]]:
    return pairwise(wall.polyline)


def _column_or_wall_at(ctx: Context, node_id: str, storey_id: str) -> bool:
    """A column spanning the storey stands on the node, or a wall on it passes through."""
    node = ctx.nodes[node_id]
    for e in ctx.project.elements:
        if isinstance(e, Column) and e.node == node_id and ctx.spans(e, storey_id):
            return True
        if (
            isinstance(e, Wall)
            and ctx.spans(e, storey_id)
            and any(_on_segment(ctx, node, a, b, inside=False) for a, b in _wall_segments(e))
        ):
            return True
    return False


def _beam_through(ctx: Context, node_id: str, storey_id: str, exclude: str) -> Beam | None:
    """A beam on the storey whose span (not its ends) passes through the node."""
    node = ctx.nodes[node_id]
    for e in ctx.project.elements:
        if (
            isinstance(e, Beam)
            and e.id != exclude
            and e.storey_id == storey_id
            and _on_segment(ctx, node, e.start_node, e.end_node, inside=True)
        ):
            return e
    return None


def beam_end_unsupported(ctx: Context) -> list[Issue]:
    issues: list[Issue] = []
    for beam in ctx.of(Beam):
        assert isinstance(beam, Beam)
        if is_cantilever(ctx.project, beam):
            continue  # its free end needs nothing; the cantilever rule checks its root
        for node_id in (beam.start_node, beam.end_node):
            if _column_or_wall_at(ctx, node_id, beam.storey_id):
                continue
            if _beam_through(ctx, node_id, beam.storey_id, beam.id) is not None:
                continue  # a secondary beam framing into another beam's span
            issues.append(
                Issue(
                    "BEAM_END_UNSUPPORTED",
                    "error",
                    element_keys(beam.id),
                    beam.storey_id,
                    f"{beam.id}: end at {node_id} is not supported by a column, wall or beam",
                    f"Add a column at {node_id}, or end {beam.id} on a beam or wall.",
                    extent=ctx.extent([beam.id]),
                )
            )
    return issues


def cantilever_unsupported(ctx: Context) -> list[Issue]:
    return [
        Issue(
            "CANTILEVER_UNSUPPORTED",
            "error",
            element_keys(beam.id),
            beam.storey_id,
            unsupported_message(beam.id),
            "Add an in-line back span, or a column or wall at the root.",
            extent=ctx.extent([beam.id]),
        )
        for beam in ctx.of(Beam)
        if isinstance(beam, Beam)
        and is_cantilever(ctx.project, beam)
        and not is_held(ctx.project, beam)
    ]


def _support_nodes(element: Column | Wall) -> tuple[str, ...]:
    return (element.node,) if isinstance(element, Column) else element.polyline


def standing_on(ctx: Context) -> list[Issue]:
    """Columns and walls starting above the lowest storey: misaligned (red), transfer onto a
    beam (amber) or on nothing (red)."""
    issues: list[Issue] = []
    storeys = ctx.project.storeys
    for e in [*ctx.of(Column), *ctx.of(Wall)]:
        assert isinstance(e, Column | Wall)
        index = ctx.lowest(e)
        if index == 0:
            continue
        below = storeys[index - 1].id
        start = storeys[index].id
        kind = "column" if isinstance(e, Column) else "wall"
        transfer: Beam | None = None
        for node_id in _support_nodes(e):
            if _column_or_wall_at(ctx, node_id, below):
                continue
            near = _nearest_column(ctx, node_id, below) if isinstance(e, Column) else None
            if near is not None:
                column, offset_mm = near
                issues.append(
                    Issue(
                        "COLUMN_STACK_MISALIGNED",
                        "error",
                        element_keys(e.id, column.id),
                        start,
                        f"{e.id} is {offset_mm:.0f} mm off {column.id} below"
                        f" (tolerance {STACK_MISALIGNMENT_MAX_mm:.0f} mm)",
                        f"Move {e.id} onto {column.id}'s position, or move {column.id}.",
                        extent=ctx.extent([e.id, column.id]),
                    )
                )
                break
            on_beam = _beam_at(ctx, node_id, below)
            if on_beam is None:
                issues.append(
                    Issue(
                        "COLUMN_NOTHING_BELOW",
                        "error",
                        element_keys(e.id),
                        start,
                        f"{e.id} starts on {storeys[index].name} with no column, wall or beam"
                        f" below it at {node_id}",
                        f"Extend {e.id} down to {storeys[index - 1].name}, or add a {kind}"
                        " or beam below.",
                        extent=ctx.extent([e.id]),
                    )
                )
                transfer = None
                break
            transfer = transfer or on_beam
        else:
            if transfer is not None:
                issues.append(
                    Issue(
                        "COLUMN_ON_BEAM",
                        "warning",
                        element_keys(e.id, transfer.id),
                        start,
                        f"{e.id} is a transfer {kind} on {transfer.id}: design {transfer.id}"
                        " for the point load",
                        f"Check {transfer.id} for the load from {e.id}, or extend {e.id} down.",
                        extent=ctx.extent([e.id, transfer.id]),
                    )
                )
    return issues


def _nearest_column(ctx: Context, node_id: str, storey_id: str) -> tuple[Column, float] | None:
    """The nearest column spanning the storey within the misalignment tolerance."""
    node = ctx.nodes[node_id]
    best: tuple[Column, float] | None = None
    for e in ctx.of(Column):
        assert isinstance(e, Column)
        if not ctx.spans(e, storey_id):
            continue
        other = ctx.nodes[e.node]
        d = math.hypot(other.x_mm - node.x_mm, other.y_mm - node.y_mm)
        within = NODE_MERGE_TOLERANCE_mm < round(d, 6) <= STACK_MISALIGNMENT_MAX_mm
        if within and (best is None or d < best[1]):
            best = (e, d)
    return best


def _beam_at(ctx: Context, node_id: str, storey_id: str) -> Beam | None:
    node = ctx.nodes[node_id]
    for e in ctx.of(Beam):
        assert isinstance(e, Beam)
        if e.storey_id == storey_id and _on_segment(
            ctx, node, e.start_node, e.end_node, inside=False
        ):
            return e
    return None


def no_foundation(ctx: Context) -> list[Issue]:
    """Columns and walls at the lowest storey without a foundation (amber, founder: becomes
    a blocker for foundation design in spec 22)."""
    founded = {s for f in ctx.of(Foundation) if isinstance(f, Foundation) for s in f.supports}
    lowest = ctx.lowest_storey_id()
    issues: list[Issue] = []
    for e in [*ctx.of(Column), *ctx.of(Wall)]:
        assert isinstance(e, Column | Wall)
        if ctx.lowest(e) != 0 or e.id in founded:
            continue
        issues.append(
            Issue(
                "NO_FOUNDATION",
                "warning",
                element_keys(e.id),
                lowest,
                f"{e.id} reaches the lowest storey with no foundation",
                f"Place a foundation under {e.id} (Foundation tool, Shift+F).",
                extent=ctx.extent([e.id]),
            )
        )
    return issues
