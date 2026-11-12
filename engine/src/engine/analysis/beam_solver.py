"""Direct stiffness solver for continuous beams (spec 03 §2, unit 2.1).

Each span is meshed into Euler-Bernoulli beam elements, with a node at every reported
station and at every load discontinuity. Distributed loads use consistent nodal loads, so
nodal deflections are exact; moments and shears come from the element end forces, which
are also exact at the nodes.

Sign conventions (results):
- loads and deflections positive downward;
- moment positive sagging (hogging negative);
- shear V = dM/dx; at a station it is the value just to the right, except at the last
  station of a span, where it is the value just to the left (so each span reports its own
  end shears);
- reactions: force positive upward, moment positive anticlockwise.
"""

import bisect
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from engine.analysis.beam_model import (
    BeamModel,
    DistributedLoad,
    LoadCase,
    PointLoad,
    SupportType,
)
from engine.analysis.errors import AnalysisInputError
from engine.analysis.segments import Segment

MIN_STATIONS_PER_SPAN = 21  # spec 03 §2: at least 21 stations per span
MERGE_TOLERANCE_RATIO = 1e-9  # positions closer than this × span are one node

Vector = npt.NDArray[np.float64]


@dataclass(frozen=True)
class SpanResult:
    """Results at evenly spaced stations along one span (x from its left support)."""

    span_index: int
    x_mm: tuple[float, ...]
    moment_Nmm: tuple[float, ...]
    shear_N: tuple[float, ...]
    deflection_mm: tuple[float, ...]
    # Every mesh element of the span, for exact M and V anywhere (see segments.py).
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Reaction:
    """Support reaction. Both are 0 at a FREE node; the moment is 0 unless FIXED."""

    support_index: int
    force_N: float
    moment_Nmm: float


@dataclass(frozen=True)
class CaseResult:
    """Analysis results for one load case."""

    case_name: str
    spans: tuple[SpanResult, ...]
    reactions: tuple[Reaction, ...]


@dataclass(frozen=True)
class _Mesh:
    node_x_mm: tuple[tuple[float, ...], ...]  # per span, local positions of its nodes
    span_first_node: tuple[int, ...]  # global index of each span's left node
    station_nodes: tuple[tuple[int, ...], ...]  # per span, global node of each station

    @property
    def node_count(self) -> int:
        return self.span_first_node[-1] + len(self.node_x_mm[-1])


def solve(model: BeamModel, case: LoadCase, stations_per_span: int = 21) -> CaseResult:
    """Analyse one load case on a continuous beam."""
    if stations_per_span < MIN_STATIONS_PER_SPAN:
        raise AnalysisInputError(
            f"stations_per_span must be >= {MIN_STATIONS_PER_SPAN}, got {stations_per_span}"
        )
    model.check_case(case)
    mesh = _build_mesh(model, case, stations_per_span)

    stiffness, element_loads, intensities = _assemble(model, case, mesh)
    nodal_loads = _nodal_loads(model, case, mesh, element_loads)
    restrained = _restrained_dofs(model, mesh)
    free = np.array([i for i in range(2 * mesh.node_count) if i not in restrained], dtype=int)

    displacements = np.zeros(2 * mesh.node_count)
    displacements[free] = np.linalg.solve(stiffness[np.ix_(free, free)], nodal_loads[free])
    residual = stiffness @ displacements - nodal_loads

    end_forces = _element_end_forces(model, mesh, displacements, element_loads)
    spans = tuple(
        _span_result(s, mesh, displacements, end_forces, intensities, stations_per_span)
        for s in range(model.span_count)
    )
    reactions = tuple(
        _reaction(i, model.supports[i], _support_node(mesh, i), residual)
        for i in range(len(model.supports))
    )
    return CaseResult(case.name, spans, reactions)


def _build_mesh(model: BeamModel, case: LoadCase, stations_per_span: int) -> _Mesh:
    node_x: list[tuple[float, ...]] = []
    first_node: list[int] = []
    station_nodes: list[tuple[int, ...]] = []
    next_first = 0
    for s, span_mm in enumerate(model.spans_mm):
        stations = [span_mm * k / (stations_per_span - 1) for k in range(stations_per_span)]
        positions = _merge(sorted([*stations, *_load_positions(case, s)]), span_mm)
        node_x.append(positions)
        first_node.append(next_first)
        station_nodes.append(tuple(next_first + _nearest(positions, x) for x in stations))
        next_first += len(positions) - 1  # the right support is the next span's left node
    return _Mesh(tuple(node_x), tuple(first_node), tuple(station_nodes))


def _load_positions(case: LoadCase, span_index: int) -> list[float]:
    positions: list[float] = []
    for load in case.loads:
        if load.span_index != span_index:
            continue
        if isinstance(load, PointLoad):
            positions.append(load.position_mm)
        else:
            positions += [load.start_mm, load.end_mm]
    return positions


def _merge(sorted_x_mm: list[float], span_mm: float) -> tuple[float, ...]:
    tolerance_mm = MERGE_TOLERANCE_RATIO * span_mm
    kept: list[float] = []
    for x in sorted_x_mm:
        if not kept or x - kept[-1] > tolerance_mm:
            kept.append(x)
    kept[-1] = span_mm  # the last node is exactly the right support
    return tuple(kept)


def _nearest(positions: tuple[float, ...], x: float) -> int:
    i = bisect.bisect_left(positions, x)
    if i == len(positions) or (i > 0 and x - positions[i - 1] < positions[i] - x):
        return i - 1
    return i


def _element_stiffness(ei_N_mm2: float, length_mm: float) -> npt.NDArray[np.float64]:
    """Euler-Bernoulli beam element, dofs (v1, θ1, v2, θ2), v upward, θ anticlockwise."""
    ln = length_mm
    return (ei_N_mm2 / ln**3) * np.array(
        [
            [12.0, 6 * ln, -12.0, 6 * ln],
            [6 * ln, 4 * ln**2, -6 * ln, 2 * ln**2],
            [-12.0, -6 * ln, 12.0, -6 * ln],
            [6 * ln, 2 * ln**2, -6 * ln, 4 * ln**2],
        ]
    )


def _consistent_loads(q1: float, q2: float, length_mm: float) -> Vector:
    """Equivalent nodal loads for a load varying linearly q1 → q2 (upward) over an element."""
    ln = length_mm
    return np.array(
        [
            ln * (7 * q1 + 3 * q2) / 20,
            ln**2 * (3 * q1 + 2 * q2) / 60,
            ln * (3 * q1 + 7 * q2) / 20,
            -(ln**2) * (2 * q1 + 3 * q2) / 60,
        ]
    )


def _intensity_down(distributed: DistributedLoad, x_mm: float) -> float:
    """Downward load intensity (N/mm) of a distributed load at x."""
    d = distributed
    slope = (d.load_end_N_per_mm - d.load_start_N_per_mm) / (d.end_mm - d.start_mm)
    return d.load_start_N_per_mm + slope * (x_mm - d.start_mm)


def _element_intensities(
    case: LoadCase, s: int, xa: float, xb: float, span_mm: float
) -> tuple[float, float]:
    """Total downward intensity at each end of the element from xa to xb."""
    tolerance_mm = MERGE_TOLERANCE_RATIO * span_mm
    qa = qb = 0.0
    for load in case.loads:
        if load.span_index != s or not isinstance(load, DistributedLoad):
            continue
        if xa >= load.start_mm - tolerance_mm and xb <= load.end_mm + tolerance_mm:
            qa += _intensity_down(load, xa)
            qb += _intensity_down(load, xb)
    return qa, qb


def _assemble(
    model: BeamModel, case: LoadCase, mesh: _Mesh
) -> tuple[npt.NDArray[np.float64], list[Vector], list[tuple[float, float]]]:
    """Global stiffness matrix, each element's consistent load vector and its downward end
    intensities (element j joins global nodes j and j + 1)."""
    size = 2 * mesh.node_count
    stiffness = np.zeros((size, size))
    element_loads: list[Vector] = []
    intensities: list[tuple[float, float]] = []
    for s, positions in enumerate(mesh.node_x_mm):
        ei = model.ei_of_span(s)
        for k in range(len(positions) - 1):
            j = mesh.span_first_node[s] + k
            xa, xb = positions[k], positions[k + 1]
            dofs = slice(2 * j, 2 * j + 4)
            stiffness[dofs, dofs] += _element_stiffness(ei, xb - xa)
            qa, qb = _element_intensities(case, s, xa, xb, model.spans_mm[s])
            intensities.append((qa, qb))
            element_loads.append(_consistent_loads(-qa, -qb, xb - xa))
    return stiffness, element_loads, intensities


def _nodal_loads(
    model: BeamModel, case: LoadCase, mesh: _Mesh, element_loads: list[Vector]
) -> Vector:
    loads = np.zeros(2 * mesh.node_count)
    for j, f in enumerate(element_loads):
        loads[2 * j : 2 * j + 4] += f
    for load in case.loads:
        if isinstance(load, PointLoad):
            s = load.span_index
            node = mesh.span_first_node[s] + _nearest(mesh.node_x_mm[s], load.position_mm)
            loads[2 * node] -= load.force_N
    return loads


def _support_node(mesh: _Mesh, support_index: int) -> int:
    if support_index < len(mesh.span_first_node):
        return mesh.span_first_node[support_index]
    return mesh.node_count - 1


def _restrained_dofs(model: BeamModel, mesh: _Mesh) -> set[int]:
    restrained: set[int] = set()
    for i, support in enumerate(model.supports):
        node = _support_node(mesh, i)
        if support is not SupportType.FREE:
            restrained.add(2 * node)
        if support is SupportType.FIXED:
            restrained.add(2 * node + 1)
    return restrained


def _element_end_forces(
    model: BeamModel, mesh: _Mesh, displacements: Vector, element_loads: list[Vector]
) -> list[Vector]:
    """Forces (V1, M1, V2, M2) the nodes apply to each element: upward, anticlockwise."""
    forces: list[Vector] = []
    for s, positions in enumerate(mesh.node_x_mm):
        ei = model.ei_of_span(s)
        for k in range(len(positions) - 1):
            j = mesh.span_first_node[s] + k
            k_e = _element_stiffness(ei, positions[k + 1] - positions[k])
            forces.append(k_e @ displacements[2 * j : 2 * j + 4] - element_loads[j])
    return forces


def _span_result(
    s: int,
    mesh: _Mesh,
    displacements: Vector,
    end_forces: list[Vector],
    intensities: list[tuple[float, float]],
    stations_per_span: int,
) -> SpanResult:
    span_mm = mesh.node_x_mm[s][-1]
    last = stations_per_span - 1
    moments: list[float] = []
    shears: list[float] = []
    for k, node in enumerate(mesh.station_nodes[s]):
        if k < last:  # element starting at this node: values just to the right
            f = end_forces[node]
            shears.append(float(f[0]))
            moments.append(float(-f[1]))
        else:  # element ending at the right support: values just to the left
            f = end_forces[node - 1]
            shears.append(float(-f[2]))
            moments.append(float(f[3]))
    return SpanResult(
        span_index=s,
        x_mm=tuple(span_mm * k / last for k in range(stations_per_span)),
        moment_Nmm=tuple(moments),
        shear_N=tuple(shears),
        deflection_mm=tuple(float(-displacements[2 * n]) for n in mesh.station_nodes[s]),
        segments=_segments(s, mesh, end_forces, intensities),
    )


def _segments(
    s: int, mesh: _Mesh, end_forces: list[Vector], intensities: list[tuple[float, float]]
) -> tuple[Segment, ...]:
    positions = mesh.node_x_mm[s]
    segments: list[Segment] = []
    for k in range(len(positions) - 1):
        j = mesh.span_first_node[s] + k
        f = end_forces[j]
        segments.append(
            Segment(
                x_start_mm=positions[k],
                x_end_mm=positions[k + 1],
                moment_start_Nmm=float(-f[1]),
                shear_start_N=float(f[0]),
                load_start_N_per_mm=intensities[j][0],
                load_end_N_per_mm=intensities[j][1],
            )
        )
    return tuple(segments)


def _reaction(i: int, support: SupportType, node: int, residual: Vector) -> Reaction:
    force_N = float(residual[2 * node]) if support is not SupportType.FREE else 0.0
    moment_Nmm = float(residual[2 * node + 1]) if support is SupportType.FIXED else 0.0
    return Reaction(i, force_N, moment_Nmm)
