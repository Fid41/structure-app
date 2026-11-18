"""Cantilever beams (spec 10 step 2d, founder).

A beam whose end was placed free (`end_condition == "free"`, a typed length) is a
cantilever while no column or wall holds its end node on the beam's storey: a column put on
the tip later turns it into an ordinary beam, and deleting that column makes it a
cantilever again. Nothing is stored for this; it is worked out from the model.

A cantilever is valid only when its start node is held:
- by a column spanning the beam's storey or a wall on that storey through the node, or
- by a back-span beam on the same storey that shares the node and runs in line with it
  (within `IN_LINE_TOLERANCE_deg`).
A beam meeting it at an angle without a column does not hold it (torsion is not in v1,
founder). Placement refuses a beam that breaks the rule; later edits that break it leave an
issue for the model validation list (spec 12).
"""

import math

from engine.model.elements import Beam, Column, Wall
from engine.model.project import Project

# Practice value (founder, decisions log): a back span counts as "in line" when its
# direction is within this angle of the cantilever's, continued through the shared node.
IN_LINE_TOLERANCE_deg = 1.0


def _storey_index(project: Project) -> dict[str, int]:
    return {s.id: i for i, s in enumerate(project.storeys)}


def _spans(order: dict[str, int], low_id: str, high_id: str, storey_id: str) -> bool:
    low, high = sorted((order[low_id], order[high_id]))
    return low <= order[storey_id] <= high


def held_by_support(project: Project, node_id: str, storey_id: str) -> bool:
    """A column spanning `storey_id` stands on the node, or a wall on it runs through it."""
    order = _storey_index(project)
    return any(
        _spans(order, e.storey_from, e.storey_to, storey_id)
        for e in project.elements
        if (isinstance(e, Column) and e.node == node_id)
        or (isinstance(e, Wall) and node_id in e.polyline)
    )


def is_cantilever(project: Project, beam: Beam) -> bool:
    return beam.end_condition == "free" and not held_by_support(
        project, beam.end_node, beam.storey_id
    )


def _direction_deg(project: Project, from_node: str, to_node: str) -> float:
    nodes = {n.id: n for n in project.nodes}
    a, b = nodes[from_node], nodes[to_node]
    return math.degrees(math.atan2(b.y_mm - a.y_mm, b.x_mm - a.x_mm))


def _in_line(project: Project, cantilever: Beam, other: Beam) -> bool:
    """`other` shares the cantilever's start node and continues it backwards."""
    root = cantilever.start_node
    if root not in (other.start_node, other.end_node):
        return False
    far = other.end_node if other.start_node == root else other.start_node
    out = _direction_deg(project, root, cantilever.end_node)
    back = _direction_deg(project, root, far)
    gap = abs((out - back) % 360.0 - 180.0)  # 0 when exactly opposite
    return gap <= IN_LINE_TOLERANCE_deg


def is_held(project: Project, cantilever: Beam) -> bool:
    if held_by_support(project, cantilever.start_node, cantilever.storey_id):
        return True
    return any(
        isinstance(e, Beam)
        and e.id != cantilever.id
        and e.storey_id == cantilever.storey_id
        and _in_line(project, cantilever, e)
        for e in project.elements
    )


def unsupported_message(beam_id: str) -> str:
    return f"{beam_id} is a cantilever with no back span or moment support"


def cantilever_issues(project: Project) -> tuple[tuple[str, str], ...]:
    """(beam id, message) for every cantilever whose start is not held."""
    return tuple(
        (e.id, unsupported_message(e.id))
        for e in project.elements
        if isinstance(e, Beam) and is_cantilever(project, e) and not is_held(project, e)
    )
