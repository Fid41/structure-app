"""Element counts for the model tree (unit 3.5c).

Per storey: beams and slabs on their own storey; columns and walls on every storey from
`storey_from` to `storey_to` (either order) in the current storey order. Foundations are
counted for the whole project (founder: their own tree section, not per storey).
"""

from dataclasses import dataclass

from engine.model.elements import Beam, Column, Foundation, Slab, Wall
from engine.model.project import Project


@dataclass(frozen=True)
class StoreyCounts:
    columns: int = 0
    beams: int = 0
    slabs: int = 0
    walls: int = 0


def storey_element_counts(project: Project) -> dict[str, StoreyCounts]:
    """Counts for every storey id of the project (zeros for an empty storey)."""
    order = {s.id: i for i, s in enumerate(project.storeys)}
    ids = [s.id for s in project.storeys]
    tally = {sid: {"columns": 0, "beams": 0, "slabs": 0, "walls": 0} for sid in ids}
    for element in project.elements:
        if isinstance(element, Beam | Slab):
            tally[element.storey_id]["beams" if isinstance(element, Beam) else "slabs"] += 1
        elif isinstance(element, Column | Wall):
            low, high = sorted((order[element.storey_from], order[element.storey_to]))
            key = "columns" if isinstance(element, Column) else "walls"
            for sid in ids[low : high + 1]:
                tally[sid][key] += 1
    return {sid: StoreyCounts(**counts) for sid, counts in tally.items()}


def foundation_count(project: Project) -> int:
    return sum(isinstance(e, Foundation) for e in project.elements)
