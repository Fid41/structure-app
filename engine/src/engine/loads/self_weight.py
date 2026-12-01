"""Self-weight of the model's elements (spec 14 step 1): geometry × concrete unit weight.

Pure: project in, characteristic dead loads out (N, mm). Rules (founder, spec 14 step 1):
- slab: full thickness over its panel (support centrelines); a cantilever slab over its
  outline (beam face to edge);
- beam: (b·h - Σ covered width × hs)·γ, where each side that has a panel slab (running to
  the beam's centreline) covers b/2 of the beam's top at that slab's thickness (internal
  beam b, edge beam b/2, no slab 0), so the slab's own weight is not counted twice; a
  cantilever slab starts at the beam's outer face and covers none of it (founder); where
  several panel slabs meet one side the thinnest counts (less removed: conservative);
- column: b·h over the full height of every storey it spans;
- wall: t·L over the full height of every storey it spans (L along its polyline).
Foundations are left to spec 22. Slabs whose panel is broken are skipped (spec 12 reports
them). Not used for display; analysis (spec 15) reads it.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from engine.codes.base import DesignCode
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.elements import Beam, Column, Slab, Wall
from engine.model.grid_geometry import Point
from engine.model.panels import Panel, detect_panels, label_point, signed_area_mm2, slab_panel
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from engine.units import kn_per_m3_to_n_per_mm3

# Share of a beam's width a slab on one side covers (founder: half the width per side).
COVERED_SHARE_PER_SIDE = 0.5


@dataclass(frozen=True)
class SlabSelfWeight:
    slab_id: str
    storey_id: str
    thickness_mm: float
    area_mm2: float
    pressure_N_per_mm2: float
    total_N: float


@dataclass(frozen=True)
class BeamSelfWeight:
    beam_id: str
    storey_id: str
    gross_area_mm2: float  # b·h
    covered_area_mm2: float  # Σ covered width × slab thickness
    line_N_per_mm: float


@dataclass(frozen=True)
class ColumnSelfWeight:
    column_id: str
    storey_id: str
    height_mm: float
    total_N: float


@dataclass(frozen=True)
class WallSelfWeight:
    wall_id: str
    storey_id: str
    length_mm: float
    height_mm: float
    line_N_per_mm: float  # per metre run of wall, over the storey height
    total_N: float


@dataclass(frozen=True)
class SelfWeights:
    unit_weight_kN_per_m3: float
    slabs: tuple[SlabSelfWeight, ...]
    beams: tuple[BeamSelfWeight, ...]
    columns: tuple[ColumnSelfWeight, ...]
    walls: tuple[WallSelfWeight, ...]


def unit_weight_kN_per_m3(settings: ProjectSettings, code: DesignCode) -> float:
    """The project's concrete unit weight, else the design code's default."""
    given = settings.concrete_unit_weight_kN_per_m3
    return given if given is not None else code.concrete_unit_weight_kN_per_m3


def self_weights(
    project: Project,
    unit_weight: float,
    panels: Mapping[str, tuple[Panel, ...]] | None = None,
) -> SelfWeights:
    """Self-weight of every slab, beam, column and wall; `unit_weight` in kN/m³. `panels` per
    storey may be passed when the caller already has them."""
    gamma_N_per_mm3 = kn_per_m3_to_n_per_mm3(unit_weight)
    elements = project.elements
    order = [s.id for s in project.storeys]
    heights = {s.id: s.height_mm for s in project.storeys}
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    if panels is None:
        panels = {sid: detect_panels(project, sid) for sid in order}
    slabs = [e for e in elements if isinstance(e, Slab)]
    beams = {e.id: e for e in elements if isinstance(e, Beam)}

    slab_weights: list[SlabSelfWeight] = []
    # thickness of the slabs on each side of each beam: beam id → side (+1 left, -1 right)
    sides: dict[str, dict[int, list[float]]] = {}
    for slab in slabs:
        polygon = slab_polygon(project, slab, beams, panels[slab.storey_id])
        if polygon is None:
            continue
        area = abs(signed_area_mm2(polygon))
        pressure = slab.thickness_mm * gamma_N_per_mm3
        slab_weights.append(
            SlabSelfWeight(
                slab.id, slab.storey_id, slab.thickness_mm, area, pressure, pressure * area
            )
        )
        if slab.cantilever is not None:
            continue  # it starts at the beam's outer face: it covers none of the beam
        inside = label_point(polygon)
        for member in slab.boundary:
            beam = beams.get(member)
            if beam is not None:
                side = _side(nodes, beam, inside)
                sides.setdefault(beam.id, {}).setdefault(side, []).append(slab.thickness_mm)

    beam_weights = []
    for beam in beams.values():
        gross = beam.b_mm * beam.h_mm
        # thinnest slab on a side when several meet it there (less removed: conservative)
        covered = sum(
            COVERED_SHARE_PER_SIDE * beam.b_mm * min(t) for t in sides.get(beam.id, {}).values()
        )
        net = max(gross - covered, 0.0)
        beam_weights.append(
            BeamSelfWeight(beam.id, beam.storey_id, gross, covered, net * gamma_N_per_mm3)
        )

    column_weights = [
        ColumnSelfWeight(c.id, sid, heights[sid], c.b_mm * c.h_mm * heights[sid] * gamma_N_per_mm3)
        for c in elements
        if isinstance(c, Column)
        for sid in _spanned(order, c.storey_from, c.storey_to)
    ]
    wall_weights = []
    for w in (e for e in elements if isinstance(e, Wall)):
        length = sum(
            math.dist((nodes[a].x_mm, nodes[a].y_mm), (nodes[b].x_mm, nodes[b].y_mm))
            for a, b in zip(w.polyline, w.polyline[1:], strict=False)
        )
        for sid in _spanned(order, w.storey_from, w.storey_to):
            line = w.thickness_mm * heights[sid] * gamma_N_per_mm3
            wall_weights.append(
                WallSelfWeight(w.id, sid, length, heights[sid], line, line * length)
            )
    return SelfWeights(
        unit_weight,
        tuple(slab_weights),
        tuple(beam_weights),
        tuple(column_weights),
        tuple(wall_weights),
    )


def slab_polygon(
    project: Project, slab: Slab, beams: dict[str, Beam], panels: tuple[Panel, ...]
) -> tuple[Point, ...] | None:
    if slab.cantilever is not None:
        beam = beams.get(slab.boundary[0])
        return None if beam is None else cantilever_outline(project, beam, slab.cantilever)
    panel = slab_panel(project, slab, panels)
    return None if panel is None else panel.polygon


def _side(nodes: dict[str, Point], beam: Beam, at: Point) -> int:
    """+1 when `at` is left of the beam (start → end), else -1."""
    a, b = nodes[beam.start_node], nodes[beam.end_node]
    cross = (b.x_mm - a.x_mm) * (at.y_mm - a.y_mm) - (b.y_mm - a.y_mm) * (at.x_mm - a.x_mm)
    return 1 if cross > 0 else -1


def _spanned(order: list[str], low_id: str, high_id: str) -> list[str]:
    low, high = sorted((order.index(low_id), order.index(high_id)))
    return order[low : high + 1]
