"""Cantilever slabs (spec 10 step 3c, unit 3.7, founder).

A cantilever slab runs the full length of one beam, from the beam's outer face out by the
clear projection (the dimension on architectural drawings): its outline edge lies
b/2 + projection from the beam centreline. It follows the beam (and so the grid) because it
is built from the beam's nodes. Plan geometry in world mm, display and rule checks only.

Rules (no torsion design in v1):
- a slab must continue on the other side of the beam: a placed slab whose panel lies there
  and has the beam on its boundary (the back slab);
- the cantilever may not overlap a panel (place a slab inside it instead) or another
  cantilever slab.
Placement refuses a cantilever that breaks them; later edits that break them leave an issue
for the model validation list (spec 12). Corner squares between cantilevers on two beams
meeting at a corner are not modelled in v1 (open item).
"""

import math
from collections.abc import Iterable, Sequence

from engine.model.elements import Beam, CantileverSide, Slab, SlabCantilever
from engine.model.grid_geometry import Point
from engine.model.panels import Panel, contains, matching, panel_at, signed_area_mm2
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project

# Points along the beam where the back side is probed for a slab (fractions of its length):
# more than one, so a back side split into two bays at mid-span still finds a panel.
BACK_PROBE_FRACTIONS = (0.25, 0.5, 0.75)


class CantileverSlabError(ValueError):
    """The cantilever slab cannot be placed (422 with the message)."""


def _frame(project: Project, beam: Beam) -> tuple[Point, Point, float, float]:
    """Beam start, end and its left unit normal (start to end)."""
    nodes = {n.id: n for n in project.nodes}
    a, b = nodes[beam.start_node], nodes[beam.end_node]
    length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
    nx, ny = -(b.y_mm - a.y_mm) / length, (b.x_mm - a.x_mm) / length
    return Point(a.x_mm, a.y_mm), Point(b.x_mm, b.y_mm), nx, ny


def _sign(side: CantileverSide) -> float:
    return 1.0 if side == "left" else -1.0


def side_toward(project: Project, beam: Beam, toward: Point) -> CantileverSide:
    """The side of the beam that `toward` lies on."""
    a, _, nx, ny = _frame(project, beam)
    off = (toward.x_mm - a.x_mm) * nx + (toward.y_mm - a.y_mm) * ny
    if abs(off) <= NODE_MERGE_TOLERANCE_mm:
        raise CantileverSlabError(f"point to one side of {beam.id} to give the side")
    return "left" if off > 0 else "right"


def outline(project: Project, beam: Beam, cantilever: SlabCantilever) -> tuple[Point, ...]:
    """Anticlockwise rectangle: the beam's outer face to b/2 + projection, full length."""
    a, b, nx, ny = _frame(project, beam)
    s = _sign(cantilever.side)
    inner = beam.b_mm / 2
    outer = inner + cantilever.projection_mm

    def at(p: Point, offset_mm: float) -> Point:
        return Point(p.x_mm + s * nx * offset_mm, p.y_mm + s * ny * offset_mm)

    ring = (at(a, inner), at(b, inner), at(b, outer), at(a, outer))
    return ring if signed_area_mm2(ring) > 0 else tuple(reversed(ring))


def back_slab(
    project: Project, beam: Beam, side: CantileverSide, panels: Sequence[Panel]
) -> str | None:
    """The placed slab across the beam from `side`, or None."""
    a, b, nx, ny = _frame(project, beam)
    s = -_sign(side)
    face = beam.b_mm / 2
    slabs = [e for e in project.elements if isinstance(e, Slab) and e.cantilever is None]
    for t in BACK_PROBE_FRACTIONS:
        probe = Point(
            a.x_mm + t * (b.x_mm - a.x_mm) + s * nx * face,
            a.y_mm + t * (b.y_mm - a.y_mm) + s * ny * face,
        )
        panel = panel_at(panels, probe)
        if panel is None or beam.id not in panel.members:
            continue
        if len(matching(panels, panel.members)) != 1:
            continue
        for slab in slabs:
            if slab.storey_id == beam.storey_id and set(slab.boundary) == panel.member_set:
                return slab.id
    return None


def polygons_overlap(first: Sequence[Point], second: Sequence[Point]) -> bool:
    """Interiors overlap: two edges cross properly, or the vertex mean of one lies inside the
    other (covers nesting when one of them is convex, as the cantilever rectangle always
    is). Touching edges and corners do not count."""
    for p, q in _edges(first):
        for r, w in _edges(second):
            if _cross_properly(p, q, r, w):
                return True
    return contains(second, _mean(first)) or contains(first, _mean(second))


def _edges(polygon: Sequence[Point]) -> Iterable[tuple[Point, Point]]:
    return zip(polygon, (*polygon[1:], polygon[0]), strict=True)


def _mean(polygon: Sequence[Point]) -> Point:
    return Point(
        sum(p.x_mm for p in polygon) / len(polygon), sum(p.y_mm for p in polygon) / len(polygon)
    )


def _cross_properly(p: Point, q: Point, r: Point, w: Point) -> bool:
    dx, dy = q.x_mm - p.x_mm, q.y_mm - p.y_mm
    ex, ey = w.x_mm - r.x_mm, w.y_mm - r.y_mm
    denominator = dx * ey - dy * ex
    if abs(denominator) <= 1e-9 * math.hypot(dx, dy) * math.hypot(ex, ey):
        return False  # parallel: touching or collinear, not a crossing
    fx, fy = r.x_mm - p.x_mm, r.y_mm - p.y_mm
    t = (fx * ey - fy * ex) / denominator
    u = (fx * dy - fy * dx) / denominator
    eps_t = NODE_MERGE_TOLERANCE_mm / math.hypot(dx, dy)
    eps_u = NODE_MERGE_TOLERANCE_mm / math.hypot(ex, ey)
    return eps_t < t < 1 - eps_t and eps_u < u < 1 - eps_u


def no_back_slab_message(slab_id: str, beam_id: str) -> str:
    return f"{slab_id} is a cantilever slab with no back slab across {beam_id}"


def problems(project: Project, slab: Slab, panels: Sequence[Panel]) -> list[str]:
    """Why the cantilever slab breaks the rules (empty when it is valid)."""
    assert slab.cantilever is not None
    beam = next(e for e in project.elements if e.id == slab.boundary[0])
    assert isinstance(beam, Beam)
    found: list[str] = []
    ring = outline(project, beam, slab.cantilever)
    if any(polygons_overlap(ring, p.polygon) for p in panels):
        found.append(
            f"{slab.id} overlaps a panel on storey {slab.storey_id}:"
            " place a slab inside the panel instead"
        )
    for other in project.elements:
        if (
            isinstance(other, Slab)
            and other.cantilever is not None
            and other.id != slab.id
            and other.storey_id == slab.storey_id
        ):
            support = next(e for e in project.elements if e.id == other.boundary[0])
            assert isinstance(support, Beam)
            if polygons_overlap(ring, outline(project, support, other.cantilever)):
                found.append(f"{slab.id} overlaps cantilever slab {other.id}")
    if back_slab(project, beam, slab.cantilever.side, panels) is None:
        found.append(no_back_slab_message(slab.id, beam.id))
    return found
