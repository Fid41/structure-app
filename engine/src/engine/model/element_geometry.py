"""Plan outlines of columns, beams and walls for the canvas (spec 10 steps 2a, 3).

World mm, plan y up, angles anticlockwise. Display geometry only: never used for
engineering. The UI only maps these points to pixels.

- Column: a b × h rectangle centred on its node, b along the column's own x axis turned
  `angle_deg`; corners anticlockwise from (-b/2, -h/2).
- Beam: a band b wide along the line from start node to end node; corners start-right,
  end-right, end-left, start-left (right = clockwise side of start → end); label at the
  middle, text turned with the beam and kept readable in (-90, 90].
- Wall: one band `thickness` wide per polyline segment (as a beam); label at the middle of
  the longest segment.
"""

import itertools
import math
from dataclasses import dataclass

from engine.model.elements import Beam, Column, Wall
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


@dataclass(frozen=True)
class WallPlan:
    wall: Wall
    storey_ids: tuple[str, ...]  # every storey it spans, lowest first
    points: tuple[Point, ...]  # the polyline
    outlines: tuple[tuple[Point, ...], ...]  # one band per segment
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


def _spanned(project: Project, element: Column | Wall) -> tuple[str, ...]:
    ids = [s.id for s in project.storeys]
    low, high = sorted((ids.index(element.storey_from), ids.index(element.storey_to)))
    return tuple(ids[low : high + 1])


def wall_plans(project: Project) -> tuple[WallPlan, ...]:
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    plans: list[WallPlan] = []
    for e in project.elements:
        if not isinstance(e, Wall):
            continue
        points = tuple(nodes[n] for n in e.polyline)
        pairs = list(itertools.pairwise(points))
        start, end = max(pairs, key=lambda ab: math.dist(_xy(ab[0]), _xy(ab[1])))
        middle = Point((start.x_mm + end.x_mm) / 2, (start.y_mm + end.y_mm) / 2)
        angle = math.degrees(math.atan2(end.y_mm - start.y_mm, end.x_mm - start.x_mm))
        plans.append(
            WallPlan(
                e,
                _spanned(project, e),
                points,
                tuple(beam_outline(a, b, e.thickness_mm) for a, b in pairs),
                middle,
                readable_angle_deg(angle),
            )
        )
    return tuple(plans)


def _xy(p: Point) -> tuple[float, float]:
    return p.x_mm, p.y_mm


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
