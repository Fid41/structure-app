"""Plan outlines of columns and beams for the canvas (spec 10 step 2a).

World mm, plan y up, angles anticlockwise. Display geometry only: never used for
engineering. The UI only maps these points to pixels.

- Column: a b × h rectangle centred on its node, b along the column's own x axis turned
  `angle_deg`; corners anticlockwise from (-b/2, -h/2).
- Beam: a band b wide along the line from start node to end node; corners start-right,
  end-right, end-left, start-left (right = clockwise side of start → end); label at the
  middle, text turned with the beam and kept readable in (-90, 90].
"""

import math
from dataclasses import dataclass

from engine.model.elements import Beam, Column
from engine.model.grid_geometry import Point, readable_angle_deg
from engine.model.project import Project


@dataclass(frozen=True)
class ColumnPlan:
    column: Column
    storey_ids: tuple[str, ...]  # every storey it spans, lowest first
    centre: Point
    outline: tuple[Point, ...]


@dataclass(frozen=True)
class BeamPlan:
    beam: Beam
    start: Point
    end: Point
    outline: tuple[Point, ...]
    label_point: Point
    text_angle_deg: float


def column_outline(centre: Point, b_mm: float, h_mm: float, angle_deg: float) -> tuple[Point, ...]:
    angle = math.radians(angle_deg)
    cos, sin = math.cos(angle), math.sin(angle)
    corners = (
        (-b_mm / 2, -h_mm / 2),
        (b_mm / 2, -h_mm / 2),
        (b_mm / 2, h_mm / 2),
        (-b_mm / 2, h_mm / 2),
    )
    return tuple(
        Point(centre.x_mm + u * cos - v * sin, centre.y_mm + u * sin + v * cos) for u, v in corners
    )


def beam_outline(start: Point, end: Point, b_mm: float) -> tuple[Point, ...]:
    length = math.hypot(end.x_mm - start.x_mm, end.y_mm - start.y_mm)
    # unit normal to the left of start → end, times b/2
    nx = -(end.y_mm - start.y_mm) / length * b_mm / 2
    ny = (end.x_mm - start.x_mm) / length * b_mm / 2
    return (
        Point(start.x_mm - nx, start.y_mm - ny),
        Point(end.x_mm - nx, end.y_mm - ny),
        Point(end.x_mm + nx, end.y_mm + ny),
        Point(start.x_mm + nx, start.y_mm + ny),
    )


def _spanned(project: Project, column: Column) -> tuple[str, ...]:
    ids = [s.id for s in project.storeys]
    low, high = sorted((ids.index(column.storey_from), ids.index(column.storey_to)))
    return tuple(ids[low : high + 1])


def element_plans(project: Project) -> tuple[tuple[ColumnPlan, ...], tuple[BeamPlan, ...]]:
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    columns: list[ColumnPlan] = []
    beams: list[BeamPlan] = []
    for e in project.elements:
        if isinstance(e, Column):
            centre = nodes[e.node]
            outline = column_outline(centre, e.b_mm, e.h_mm, e.angle_deg)
            columns.append(ColumnPlan(e, _spanned(project, e), centre, outline))
        elif isinstance(e, Beam):
            start, end = nodes[e.start_node], nodes[e.end_node]
            middle = Point((start.x_mm + end.x_mm) / 2, (start.y_mm + end.y_mm) / 2)
            angle = math.degrees(math.atan2(end.y_mm - start.y_mm, end.x_mm - start.x_mm))
            beams.append(
                BeamPlan(
                    e,
                    start,
                    end,
                    beam_outline(start, end, e.b_mm),
                    middle,
                    readable_angle_deg(angle),
                )
            )
    return tuple(columns), tuple(beams)
