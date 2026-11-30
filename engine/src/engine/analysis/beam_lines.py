"""Continuous beam lines and what holds them (spec 15 step 2, unit 4.2).

Beams on one storey that share a node and run within `IN_LINE_TOLERANCE_deg` of a straight
line form one beam line, measured from its first node. Its support points:
- a node with a column spanning the storey or a wall on it running through it (pinned);
- a line end on another line's span, at its node or part-way along one of its beams: the
  line rests on that line (beam-on-beam, pinned; solved first);
- a free cantilever tip (free).
Interior nodes with nothing under them are not supports. Two lines that both run through a
node with no column hold neither each other (independent; validation warns). A line with a
single support point (a cantilever off a column) is fixed there.
"""

import itertools
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from engine.analysis.beam_model import SupportType
from engine.analysis.errors import AnalysisInputError
from engine.model.elements import Beam, Column, Wall
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project
from engine.validation.cantilevers import IN_LINE_TOLERANCE_deg

HolderKind = Literal["column", "wall", "beam", "free"]


@dataclass(frozen=True)
class Holder:
    kind: HolderKind
    element_id: str | None  # column or wall id, or the carrying line's id
    position_mm: float | None = None  # along the carrying line


@dataclass(frozen=True)
class SupportPoint:
    node_id: str
    x_mm: float  # along this line
    holder: Holder
    support: SupportType


@dataclass(frozen=True)
class LineBeam:
    beam_id: str
    start_x_mm: float  # where the beam's start node lies along the line
    end_x_mm: float

    def x_mm(self, along_beam_mm: float) -> float:
        """Line position of a point `along_beam_mm` from the beam's start node."""
        sign = 1.0 if self.end_x_mm >= self.start_x_mm else -1.0
        return self.start_x_mm + sign * along_beam_mm


@dataclass(frozen=True)
class BeamLine:
    id: str  # "B1+B2+B3"
    storey_id: str
    beams: tuple[LineBeam, ...]
    node_x_mm: dict[str, float]  # every node on the line
    supports: tuple[SupportPoint, ...]

    @property
    def spans_mm(self) -> tuple[float, ...]:
        xs = [s.x_mm for s in self.supports]
        return tuple(b - a for a, b in itertools.pairwise(xs))


@dataclass(frozen=True)
class _Chain:
    beams: tuple[Beam, ...]
    node_x_mm: dict[str, float]
    start: tuple[float, float]
    direction: tuple[float, float]

    @property
    def id(self) -> str:
        return "+".join(b.id for b in self.beams)


def beam_lines(project: Project, storey_id: str) -> tuple[BeamLine, ...]:
    """The storey's beam lines, in the order they must be solved (resting lines first)."""
    chains = _chains(project, storey_id)
    supports = _supports(project, storey_id)
    lines = [_line(project, storey_id, chain, chains, supports) for chain in chains]
    return _solve_order(lines)


def crossings(project: Project, storey_id: str) -> list[tuple[str, str, str]]:
    """(beam, beam, node) where two lines both run through a node with no column or wall."""
    supports = _supports(project, storey_id)
    through: dict[str, list[_Chain]] = defaultdict(list)
    for chain in _chains(project, storey_id):
        for node in _interior(chain):
            through[node].append(chain)
    found = []
    for node, lines in through.items():
        if len(lines) > 1 and node not in supports:
            for i, a in enumerate(lines):
                found += [(_beam_at(a, node), _beam_at(b, node), node) for b in lines[i + 1 :]]
    return sorted(found)


# --- grouping ----------------------------------------------------------------------------


def _xy(project: Project) -> dict[str, tuple[float, float]]:
    return {n.id: (n.x_mm, n.y_mm) for n in project.nodes}


def _in_line(xy: dict[str, tuple[float, float]], first: Beam, second: Beam) -> bool:
    shared = {first.start_node, first.end_node} & {second.start_node, second.end_node}
    if len(shared) != 1:
        return False
    (node,) = shared
    far_a = first.end_node if first.start_node == node else first.start_node
    far_b = second.end_node if second.start_node == node else second.start_node
    o = xy[node]
    angle_a = math.atan2(xy[far_a][1] - o[1], xy[far_a][0] - o[0])
    angle_b = math.atan2(xy[far_b][1] - o[1], xy[far_b][0] - o[0])
    gap = abs(math.degrees(angle_a - angle_b) % 360.0 - 180.0)
    return gap <= IN_LINE_TOLERANCE_deg


def _chains(project: Project, storey_id: str) -> list[_Chain]:
    xy = _xy(project)
    beams = [e for e in project.elements if isinstance(e, Beam) and e.storey_id == storey_id]
    at_node: dict[str, list[Beam]] = defaultdict(list)
    for beam in beams:
        at_node[beam.start_node].append(beam)
        at_node[beam.end_node].append(beam)
    partners: dict[str, list[Beam]] = {b.id: [] for b in beams}
    for meeting in at_node.values():
        for i, first in enumerate(meeting):
            for second in meeting[i + 1 :]:
                if _in_line(xy, first, second):
                    partners[first.id].append(second)
                    partners[second.id].append(first)
    seen: set[str] = set()
    chains = []
    for beam in beams:
        if beam.id in seen or len(partners[beam.id]) > 1:
            continue  # start the walk at a chain end
        ordered = _walk(beam, partners)
        seen.update(b.id for b in ordered)
        chains.append(_chain(xy, ordered))
    return chains


def _walk(first: Beam, partners: dict[str, list[Beam]]) -> list[Beam]:
    ordered = [first]
    while True:
        taken = {o.id for o in ordered}
        nxt = [b for b in partners[ordered[-1].id] if b.id not in taken]
        if not nxt:
            return ordered
        ordered.append(nxt[0])


def _chain(xy: dict[str, tuple[float, float]], beams: Sequence[Beam]) -> _Chain:
    first = beams[0]
    if len(beams) > 1:
        shared = {first.start_node, first.end_node} & {beams[1].start_node, beams[1].end_node}
        start_node = first.end_node if first.start_node in shared else first.start_node
    else:
        start_node = first.start_node
    far = first.end_node if start_node == first.start_node else first.start_node
    o, f = xy[start_node], xy[far]
    length = math.dist(o, f)
    direction = ((f[0] - o[0]) / length, (f[1] - o[1]) / length)
    nodes = {n for b in beams for n in (b.start_node, b.end_node)}
    along = {n: (xy[n][0] - o[0]) * direction[0] + (xy[n][1] - o[1]) * direction[1] for n in nodes}
    return _Chain(tuple(beams), along, o, direction)


def _interior(chain: _Chain) -> list[str]:
    ordered = sorted(chain.node_x_mm, key=chain.node_x_mm.__getitem__)
    return ordered[1:-1]


def _beam_at(chain: _Chain, node: str) -> str:
    return next(b.id for b in chain.beams if node in (b.start_node, b.end_node))


# --- supports ----------------------------------------------------------------------------


def _supports(project: Project, storey_id: str) -> dict[str, Holder]:
    """Node → the first column spanning the storey on it, or wall on it running through it."""
    order = {s.id: i for i, s in enumerate(project.storeys)}
    at = order[storey_id]
    found: dict[str, Holder] = {}
    for e in project.elements:
        if isinstance(e, Column | Wall):
            low, high = sorted((order[e.storey_from], order[e.storey_to]))
            if low <= at <= high:
                kind: HolderKind = "column" if isinstance(e, Column) else "wall"
                for node in (e.node,) if isinstance(e, Column) else e.polyline:
                    found.setdefault(node, Holder(kind, e.id))
    return found


def line_position(project: Project, storey_id: str, node_id: str) -> tuple[str, float] | None:
    """(line id, position along it) of the storey's beam line that `node_id` lies on: one of
    its nodes or part-way along one of its beams. Where a transfer column or wall lands."""
    p = _xy(project)[node_id]
    for chain in _chains(project, storey_id):
        if node_id in chain.node_x_mm:
            return chain.id, chain.node_x_mm[node_id]
        x = _on_span(p, chain)
        if x is not None:
            return chain.id, x
    return None


def _on_span(p: tuple[float, float], chain: _Chain) -> float | None:
    """Position along `chain` of a point strictly inside its length on its line, else None."""
    dx, dy = p[0] - chain.start[0], p[1] - chain.start[1]
    x = dx * chain.direction[0] + dy * chain.direction[1]
    off = abs(dx * chain.direction[1] - dy * chain.direction[0])
    xs = sorted(chain.node_x_mm.values())
    inside = xs[0] + NODE_MERGE_TOLERANCE_mm < x < xs[-1] - NODE_MERGE_TOLERANCE_mm
    return x if off <= NODE_MERGE_TOLERANCE_mm and inside else None


def _resting_on(
    project: Project, node: str, chain: _Chain, chains: Sequence[_Chain]
) -> Holder | None:
    """The other line whose span the end `node` of `chain` lies on."""
    p = _xy(project)[node]
    for other in chains:
        if other is chain:
            continue
        if node in _interior(other):
            return Holder("beam", other.id, other.node_x_mm[node])
        x = _on_span(p, other)
        if x is not None:
            return Holder("beam", other.id, x)
    return None


def _line(
    project: Project,
    storey_id: str,
    chain: _Chain,
    chains: Sequence[_Chain],
    supports: dict[str, Holder],
) -> BeamLine:
    ordered = sorted(chain.node_x_mm, key=chain.node_x_mm.__getitem__)
    ends = {ordered[0], ordered[-1]}
    points = []
    for node in ordered:
        holder = supports.get(node)
        if holder is None and node in ends:
            holder = _resting_on(project, node, chain, chains)
            if holder is None and any(
                b.end_condition == "free" and b.end_node == node for b in chain.beams
            ):
                holder = Holder("free", None)
            if holder is None:
                raise AnalysisInputError(
                    f"{_beam_at(chain, node)}: end at {node} is not supported by a column, "
                    "wall or beam"
                )
        if holder is not None:
            kind = SupportType.FREE if holder.kind == "free" else SupportType.PINNED
            points.append(SupportPoint(node, chain.node_x_mm[node], holder, kind))
    held = [p for p in points if p.support != SupportType.FREE]
    if len(held) == 1:  # a cantilever off a column: fixed at its root
        points = [
            SupportPoint(p.node_id, p.x_mm, p.holder, SupportType.FIXED) if p is held[0] else p
            for p in points
        ]
    beams = tuple(
        LineBeam(b.id, chain.node_x_mm[b.start_node], chain.node_x_mm[b.end_node])
        for b in chain.beams
    )
    return BeamLine(chain.id, storey_id, beams, chain.node_x_mm, tuple(points))


def _solve_order(lines: Sequence[BeamLine]) -> tuple[BeamLine, ...]:
    """Lines resting on others before the lines that carry them."""
    rests_on = {
        line.id: {s.holder.element_id for s in line.supports if s.holder.kind == "beam"}
        for line in lines
    }
    done: list[BeamLine] = []
    remaining = list(lines)
    while remaining:
        ready = [
            line
            for line in remaining
            if not any(line.id in rests_on[other.id] for other in remaining if other is not line)
        ]
        if not ready:
            a = remaining[0]
            b = next(x for x in remaining if a.id in rests_on[x.id])
            raise AnalysisInputError(f"{a.id} and {b.id} rest on each other: add a column")
        done.extend(ready)
        remaining = [line for line in remaining if line not in ready]
    return tuple(done)
