"""Loads on the plan (spec 14 step 2c), display only: per slab and per beam the assigned
loads summed by load type with their text, and every point load at its plan point. The UI
draws the text as given and picks it by the load-type filter.

Texts (founder, spec 14 step 2c): "all" = permanent and variable assigned loads,
"G 1.50 · Q 2.00 kN/m²" (G = dead + superimposed dead, Q = imposed + roof imposed; a zero
part left out; self-weight is automatic and not shown); one type = "Gk 1.00", "SDL 1.50",
"Qk 2.00", "Qk,roof 0.75" with the unit. None where the element has no such load. Never
used for engineering.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from engine.calc_trace.display import value_text
from engine.model.elements import Beam, Column, Slab
from engine.model.grid_geometry import Point, readable_angle_deg
from engine.model.loads import AreaLoad, LineLoad, PointLoad, ProjectLoadType
from engine.model.panels import detect_panels, label_point
from engine.model.project import Project
from engine.units import n_per_mm2_to_kn_per_m2, n_per_mm_to_kn_per_m, n_to_kn

from .self_weight import slab_polygon

LoadFilter = ProjectLoadType  # "wind" is never entered, so it never has a text
SHORT_NAME: dict[str, str] = {
    "dead": "Gk",
    "superimposed_dead": "SDL",
    "imposed": "Qk",
    "roof_imposed": "Qk,roof",
}
PERMANENT = ("dead", "superimposed_dead")
VARIABLE = ("imposed", "roof_imposed")


@dataclass(frozen=True)
class LoadTexts:
    all: str | None
    dead: str | None
    superimposed_dead: str | None
    imposed: str | None
    roof_imposed: str | None


@dataclass(frozen=True)
class SlabLoads:
    slab_id: str
    storey_id: str
    label_point: Point
    has_imposed: bool  # any imposed or roof imposed area load
    texts: LoadTexts


@dataclass(frozen=True)
class BeamLoads:
    beam_id: str
    storey_id: str
    start: Point
    end: Point
    text_angle_deg: float  # readable, anticlockwise in plan
    texts: LoadTexts


@dataclass(frozen=True)
class PointLoadMark:
    load_id: str
    target_id: str
    storey_id: str
    load_type: ProjectLoadType
    at: Point
    text: str  # "25.0 kN"


@dataclass(frozen=True)
class LoadsPlan:
    slabs: tuple[SlabLoads, ...]
    beams: tuple[BeamLoads, ...]
    points: tuple[PointLoadMark, ...]


def _texts(totals: dict[str, float], unit: str) -> LoadTexts:
    def one(load_type: str) -> str | None:
        value = totals.get(load_type, 0.0)
        return None if value == 0 else f"{SHORT_NAME[load_type]} {value_text(value, unit)} {unit}"

    g = sum(totals.get(t, 0.0) for t in PERMANENT)
    q = sum(totals.get(t, 0.0) for t in VARIABLE)
    parts = [f"{name} {value_text(v, unit)}" for name, v in (("G", g), ("Q", q)) if v != 0]
    return LoadTexts(
        all=f"{' · '.join(parts)} {unit}" if parts else None,
        dead=one("dead"),
        superimposed_dead=one("superimposed_dead"),
        imposed=one("imposed"),
        roof_imposed=one("roof_imposed"),
    )


def loads_plan(project: Project) -> LoadsPlan:
    loads = project.loads
    case_type = {c.id: c.load_type for c in loads.cases}
    elements = {e.id: e for e in project.elements}
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    area: dict[str, dict[str, float]] = {}
    line: dict[str, dict[str, float]] = {}
    points: list[PointLoadMark] = []
    for load in loads.applied:
        load_type = case_type[load.case_id]
        if isinstance(load, AreaLoad):
            totals = area.setdefault(load.target_id, {})
            totals[load_type] = totals.get(load_type, 0.0) + n_per_mm2_to_kn_per_m2(
                load.value_N_per_mm2
            )
        elif isinstance(load, LineLoad):
            totals = line.setdefault(load.target_id, {})
            totals[load_type] = totals.get(load_type, 0.0) + n_per_mm_to_kn_per_m(
                load.value_N_per_mm
            )
        elif isinstance(load, PointLoad):
            mark = _point_mark(load, load_type, elements, nodes)
            if mark is not None:
                points.append(mark)
    panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    slabs = []
    for slab in (e for e in project.elements if isinstance(e, Slab)):
        polygon = slab_polygon(project, slab, beams, panels[slab.storey_id])
        if polygon is None:
            continue  # a broken slab is not drawn
        totals = area.get(slab.id, {})
        slabs.append(
            SlabLoads(
                slab.id,
                slab.storey_id,
                label_point(polygon),
                any(totals.get(t, 0.0) != 0 for t in VARIABLE),
                _texts(totals, "kN/m²"),
            )
        )
    beam_marks = []
    for b in beams.values():
        if b.id not in line:
            continue
        a, e = nodes[b.start_node], nodes[b.end_node]
        angle = readable_angle_deg(math.degrees(math.atan2(e.y_mm - a.y_mm, e.x_mm - a.x_mm)))
        beam_marks.append(BeamLoads(b.id, b.storey_id, a, e, angle, _texts(line[b.id], "kN/m")))
    return LoadsPlan(tuple(slabs), tuple(beam_marks), tuple(points))


def _point_mark(
    point: PointLoad,
    load_type: ProjectLoadType,
    elements: Mapping[str, object],
    nodes: dict[str, Point],
) -> PointLoadMark | None:
    target = elements[point.target_id]
    text = f"{value_text(n_to_kn(point.value_N), 'kN')} kN"
    if isinstance(target, Beam) and point.position_mm is not None:
        a, b = nodes[target.start_node], nodes[target.end_node]
        length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
        t = point.position_mm / length
        at = Point(a.x_mm + t * (b.x_mm - a.x_mm), a.y_mm + t * (b.y_mm - a.y_mm))
        return PointLoadMark(point.id, target.id, target.storey_id, load_type, at, text)
    if isinstance(target, Column) and point.storey_id is not None:
        return PointLoadMark(
            point.id, target.id, point.storey_id, load_type, nodes[target.node], text
        )
    return None
