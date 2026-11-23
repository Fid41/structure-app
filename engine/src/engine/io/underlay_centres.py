"""Snap centres of small closed shapes in an underlay (spec 11 step 3b, founder).

Columns on an architect's plan are usually small closed outlines (rectangles, circles), so
the centre of every closed polyline less than `CENTRE_MAX_SIZE_mm` across (the larger side
of its bounding box) is a snap point. The centre is the polygon's area centroid; a circle,
already cut into equal straight pieces, gets its exact centre. Display and snapping only:
never structure.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from engine.io.dxf_import import DxfPolyline

CENTRE_MAX_SIZE_mm = 1200.0  # founder practice value: likely columns
_MIN_AREA_mm2 = 1e-6  # a flat (zero-area) outline has no centroid


@dataclass(frozen=True)
class ShapeCentre:
    """Centre and bounding box of a small closed shape, drawing frame, mm."""

    layer: str
    centre: tuple[float, float]
    box: tuple[float, float, float, float]  # min x, min y, max x, max y


def shape_centres(polylines: Iterable[DxfPolyline]) -> list[ShapeCentre]:
    out: list[ShapeCentre] = []
    for line in polylines:
        if not line.closed or len(line.points) < 3:
            continue
        xs = [p[0] for p in line.points]
        ys = [p[1] for p in line.points]
        box = (min(xs), min(ys), max(xs), max(ys))
        if max(box[2] - box[0], box[3] - box[1]) >= CENTRE_MAX_SIZE_mm:
            continue
        centre = _centroid(line.points, box[0], box[1])
        if centre is not None:
            out.append(ShapeCentre(line.layer, centre, box))
    return out


def _centroid(
    points: tuple[tuple[float, float], ...], ox: float, oy: float
) -> tuple[float, float] | None:
    """Area centroid (shoelace), taken about (ox, oy) to keep the products small."""
    twice_area = cx = cy = 0.0
    for i, (x0, y0) in enumerate(points):
        x1, y1 = points[(i + 1) % len(points)]
        x0, y0, x1, y1 = x0 - ox, y0 - oy, x1 - ox, y1 - oy
        cross = x0 * y1 - x1 * y0
        twice_area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(twice_area) / 2 < _MIN_AREA_mm2:
        return None
    return (ox + cx / (3 * twice_area), oy + cy / (3 * twice_area))
