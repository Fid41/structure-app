"""Nominal plan footprints of foundations for the canvas (spec 10 step 4).

World mm, plan y up, angles anticlockwise. Display only: a foundation's plan size comes
from its design (spec 22), which replaces these outlines. Until then each footprint is
its supports grown by a practice margin (founder, not a code value):

- Pad: the column's b × h rectangle grown by `PAD_MARGIN_mm` on every side, turned with
  the column. Label inside the footprint, between the column face and the edge on the
  column's -y side, turned with the column.
- Combined: a rectangle along the line from the first column to the second that takes in
  both column outlines, grown by `COMBINED_MARGIN_mm`; label between the columns, inside
  the footprint on its -v side.
- Strip: one band per wall segment, the wall thickness grown by `STRIP_MARGIN_mm` on each
  side and at each end; label beside the longest segment, on its right-hand side.

All on the lowest storey (foundations sit under supports that reach it).

Levels for the 3D view (spec 13 step 1, founder; display only, "not sized"): the underside
is at the soil's founding depth below the base level of the lowest storey, the top a
nominal thickness above it (pad and combined `PAD_DISPLAY_THICKNESS_mm`, strip
`STRIP_DISPLAY_THICKNESS_mm`). A soil without a founding depth gets
`DEFAULT_DISPLAY_FOUNDING_DEPTH_mm` and the foundation is drawn ghosted (`depth_assumed`).
"""

import math
from dataclasses import dataclass

from pydantic import JsonValue

from engine.model.element_geometry import beam_outline, column_outline
from engine.model.elements import Column, Foundation, Wall
from engine.model.grid_geometry import Point, readable_angle_deg
from engine.model.project import Project

PAD_MARGIN_mm = 500.0
STRIP_MARGIN_mm = 200.0
COMBINED_MARGIN_mm = 500.0
# 3D display values (founder, spec 13 step 1), not design values.
PAD_DISPLAY_THICKNESS_mm = 500.0  # pad and combined
STRIP_DISPLAY_THICKNESS_mm = 300.0
DEFAULT_DISPLAY_FOUNDING_DEPTH_mm = 1000.0


@dataclass(frozen=True)
class FoundationPlan:
    foundation: Foundation
    storey_id: str  # the lowest storey
    outlines: tuple[tuple[Point, ...], ...]  # anticlockwise; one per wall segment for a strip
    label_point: Point
    text_angle_deg: float
    bottom_mm: float  # underside, at the founding depth below the base level
    top_mm: float  # bottom + nominal display thickness
    depth_assumed: bool  # the soil has no founding depth: display default, drawn ghosted
    size_mm: tuple[float, float, float] | None = None  # designed L × B × h (spec 22), else None
    roles: tuple[str, ...] = ()  # one per outline: "footing", or a strap's two pads and beam
    note_text: str | None = None  # designed sizes, else None ("not sized")
    heights_mm: tuple[float, ...] = ()  # per outline when they differ (a strap's pads and beam)

    @property
    def outline_tops_mm(self) -> tuple[float, ...]:
        """Top of each outline (3D): the strap beam stands at its own depth."""
        if not self.heights_mm:
            return (self.top_mm,) * len(self.outlines)
        return tuple(self.bottom_mm + h for h in self.heights_mm)


def foundation_plans(project: Project) -> tuple[FoundationPlan, ...]:
    if not project.storeys:
        return ()
    lowest = project.storeys[0].id
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    elements = {e.id: e for e in project.elements}
    soils = {s.id: s for s in project.soils}
    base_mm = project.settings.base_level_mm
    sizes = designed_sizes(project)
    layouts = designed_layouts(project)
    plans: list[FoundationPlan] = []
    for e in project.elements:
        if not isinstance(e, Foundation):
            continue
        supports = [elements[s] for s in e.supports]
        if e.foundation_type == "pad":
            column = supports[0]
            assert isinstance(column, Column)
            outlines, label, angle = _pad(column, nodes[column.node], sizes.get(e.id))
        elif e.foundation_type in ("combined", "strap"):
            first, second = supports
            assert isinstance(first, Column) and isinstance(second, Column)
            outlines, label, angle = _combined(first, second, nodes)
            if e.id in layouts:
                outlines, roles, note, heights = _two_column_layout(
                    nodes[first.node], layouts[e.id]
                )
        else:
            walls = [w for w in supports if isinstance(w, Wall)]
            outlines, label, angle = _strip(walls, nodes)
        depth_mm = soils[e.soil_ref].founding_depth_mm
        bottom_mm = base_mm - (DEFAULT_DISPLAY_FOUNDING_DEPTH_mm if depth_mm is None else depth_mm)
        size = sizes.get(e.id)
        thickness_mm = (
            size[2]
            if size
            else STRIP_DISPLAY_THICKNESS_mm
            if e.foundation_type == "strip"
            else PAD_DISPLAY_THICKNESS_mm
        )
        plans.append(
            FoundationPlan(
                e,
                lowest,
                outlines,
                label,
                readable_angle_deg(angle),
                bottom_mm,
                bottom_mm + thickness_mm,
                depth_mm is None,
                size,
                roles if e.id in layouts else ("footing",) * len(outlines),
                note if e.id in layouts else _note(size),
                heights if e.id in layouts else (),
            )
        )
    return tuple(plans)


def _note(size: tuple[float, float, float] | None) -> str | None:
    return None if size is None else f"{size[0]:g} × {size[1]:g} × {size[2]:g}"


def designed_layouts(project: Project) -> dict[str, dict[str, JsonValue]]:
    """Combined and strap footings with a stored design (spec 22 step 2d)."""
    found: dict[str, dict[str, JsonValue]] = {}
    for element_id, design in _stored_designs(project).items():
        if design.get("kind") in ("combined", "strap") and isinstance(design.get("u"), list):
            found[element_id] = design
    return found


def _two_column_layout(
    a: Point, design: dict[str, JsonValue]
) -> tuple[tuple[tuple[Point, ...], ...], tuple[str, ...], str, tuple[float, ...]]:
    """The designed outlines in footing axes (u from the first column, v across): a combined
    footing's rectangle, or a strap's boundary pad, interior pad and strap beam."""

    def num(x: JsonValue) -> float:
        assert isinstance(x, int | float)
        return float(x)

    def nums(x: JsonValue) -> list[float]:
        assert isinstance(x, list)
        return [num(v) for v in x]

    ux, uy = nums(design["u"])

    def box(u0: float, u1: float, half: float) -> tuple[Point, ...]:
        def world(u: float, v: float) -> Point:
            return Point(a.x_mm + u * ux - v * uy, a.y_mm + u * uy + v * ux)

        return (world(u0, -half), world(u1, -half), world(u1, half), world(u0, half))

    if design["kind"] == "combined":
        start, length, width = (
            num(design["start_mm"]),
            num(design["length_mm"]),
            num(design["width_mm"]),
        )
        note = f"{length:g} × {width:g} × {num(design['thickness_mm']):g}"
        return (box(start, start + length, width / 2),), ("footing",), note, ()
    pads = design["pads"]
    assert isinstance(pads, list)
    (l1, b1, h1), (l2, b2, h2) = nums(pads[0]), nums(pads[1])
    x1, spacing = num(design["x1_mm"]), num(design["spacing_mm"])
    b, h = nums(design["beam_mm"])
    outlines = (
        box(-x1, l1 - x1, b1 / 2),
        box(spacing - l2 / 2, spacing + l2 / 2, b2 / 2),
        box(l1 - x1, spacing - l2 / 2, b / 2),
    )
    note = f"{l1:g} × {b1:g} × {h1:g} + {l2:g} × {b2:g} × {h2:g}, strap {b:g} × {h:g}"
    return outlines, ("boundary pad", "interior pad", "strap beam"), note, (h1, h2, h)


def _stored_designs(project: Project) -> dict[str, dict[str, JsonValue]]:
    """Stored foundation designs whose kind is the foundation's type now: an id reused by
    another type (after an undo, or a type change) keeps its old result until the re-run,
    which is not drawn."""
    types = {e.id: e.foundation_type for e in project.elements if isinstance(e, Foundation)}
    found: dict[str, dict[str, JsonValue]] = {}
    for r in project.results:
        design = r.data.get("design") if isinstance(r.data, dict) else None
        if isinstance(design, dict) and design.get("kind") == types.get(r.element_id):
            found[r.element_id] = design
    return found


def designed_sizes(project: Project) -> dict[str, tuple[float, float, float]]:
    """Pads with a stored design (spec 22 step 1d): their L × B × h; the last design's size is
    drawn while the pad is out of date too."""
    sizes: dict[str, tuple[float, float, float]] = {}
    for element_id, design in _stored_designs(project).items():
        if design.get("kind") in ("pad", "combined", "strap"):
            dims = (design.get("length_mm"), design.get("width_mm"), design.get("thickness_mm"))
            if all(isinstance(v, int | float) for v in dims):
                sizes[element_id] = (float(dims[0]), float(dims[1]), float(dims[2]))  # type: ignore[arg-type]
    return sizes


Shape = tuple[tuple[tuple[Point, ...], ...], Point, float]


def _pad(column: Column, centre: Point, size: tuple[float, float, float] | None) -> Shape:
    """Nominal, or the designed L (along the column's x axis) × B, centred on the column."""
    length, width = (
        (size[0], size[1])
        if size
        else (column.b_mm + 2 * PAD_MARGIN_mm, column.h_mm + 2 * PAD_MARGIN_mm)
    )
    outline = column_outline(centre, length, width, column.angle_deg)
    angle = math.radians(column.angle_deg)
    off = column.h_mm / 2 + (width - column.h_mm) / 4  # down the column's own y axis
    label = Point(centre.x_mm + off * math.sin(angle), centre.y_mm - off * math.cos(angle))
    return (outline,), label, column.angle_deg


def _combined(first: Column, second: Column, nodes: dict[str, Point]) -> Shape:
    a, b = nodes[first.node], nodes[second.node]
    length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
    ux, uy = (b.x_mm - a.x_mm) / length, (b.y_mm - a.y_mm) / length
    corners = [
        *column_outline(a, first.b_mm, first.h_mm, first.angle_deg),
        *column_outline(b, second.b_mm, second.h_mm, second.angle_deg),
    ]
    us = [(p.x_mm - a.x_mm) * ux + (p.y_mm - a.y_mm) * uy for p in corners]
    vs = [-(p.x_mm - a.x_mm) * uy + (p.y_mm - a.y_mm) * ux for p in corners]
    m = COMBINED_MARGIN_mm
    u0, u1, v0, v1 = min(us) - m, max(us) + m, min(vs) - m, max(vs) + m

    def world(u: float, v: float) -> Point:
        return Point(a.x_mm + u * ux - v * uy, a.y_mm + u * uy + v * ux)

    outline = (world(u0, v0), world(u1, v0), world(u1, v1), world(u0, v1))
    label = world((u0 + u1) / 2, v0 + m / 2)
    return (outline,), label, math.degrees(math.atan2(uy, ux))


def _strip(walls: list[Wall], nodes: dict[str, Point]) -> Shape:
    m = STRIP_MARGIN_mm
    outlines: list[tuple[Point, ...]] = []
    longest: tuple[float, Point, Point, float] | None = None
    for wall in walls:
        for start_id, end_id in zip(wall.polyline, wall.polyline[1:], strict=False):
            start, end = nodes[start_id], nodes[end_id]
            length = math.hypot(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
            ux, uy = (end.x_mm - start.x_mm) / length, (end.y_mm - start.y_mm) / length
            grown_start = Point(start.x_mm - m * ux, start.y_mm - m * uy)
            grown_end = Point(end.x_mm + m * ux, end.y_mm + m * uy)
            outlines.append(beam_outline(grown_start, grown_end, wall.thickness_mm + 2 * m))
            if longest is None or length > longest[0]:
                longest = (length, start, end, wall.thickness_mm)
    assert longest is not None
    _, start, end, thickness = longest
    length = math.hypot(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
    ux, uy = (end.x_mm - start.x_mm) / length, (end.y_mm - start.y_mm) / length
    off = thickness / 2 + m / 2  # to the right of start → end
    middle = Point((start.x_mm + end.x_mm) / 2, (start.y_mm + end.y_mm) / 2)
    label = Point(middle.x_mm + off * uy, middle.y_mm - off * ux)
    return tuple(outlines), label, math.degrees(math.atan2(uy, ux))
