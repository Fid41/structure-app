"""Load types, load cases and applied loads (architecture-context.md §3, spec 14).

The project has its own load types (spec 14 §2); each is combined as one of the design
code's actions (`CODE_ACTION`). Dead is always selected: self-weight is automatic. Values
are characteristic, in N and mm (architecture-context.md §2.6).
"""

from typing import Annotated, Literal

from pydantic import Field, field_validator

from engine.codes.base import LoadType
from engine.model.base import Finite, Frozen, Id, NonNegative, Text

ProjectLoadType = Literal["dead", "superimposed_dead", "imposed", "roof_imposed", "wind"]
PROJECT_LOAD_TYPES: tuple[ProjectLoadType, ...] = (
    "dead",
    "superimposed_dead",
    "imposed",
    "roof_imposed",
    "wind",
)
LOAD_TYPE_NAMES: dict[ProjectLoadType, str] = {
    "dead": "Dead",
    "superimposed_dead": "Superimposed dead",
    "imposed": "Imposed",
    "roof_imposed": "Roof imposed",
    "wind": "Wind",
}

# The code action each project load type is combined as. Superimposed dead is permanent.
# Roof imposed is combined as imposed with the floor ψ values (founder, spec 14 step 1):
# exact for BS 8110; for EC2 the accompanying ψ0 of floors is conservative against roofs.
# VERIFY: EN 1990 Table A1.1 / UK NA Table NA.A1.1 category H (roofs) ψ0, ψ1, ψ2, to be
# used once the imposed category is selectable (open item 1.4).
CODE_ACTION: dict[ProjectLoadType, LoadType] = {
    "dead": "dead",
    "superimposed_dead": "dead",
    "imposed": "imposed",
    "roof_imposed": "imposed",
    "wind": "wind",
}


class LoadCase(Frozen):
    id: Id
    name: Text
    load_type: ProjectLoadType


class AreaLoad(Frozen):
    kind: Literal["area"] = "area"
    id: Id
    case_id: Id
    target_id: Id  # slab
    value_N_per_mm2: Finite


class LineLoad(Frozen):
    kind: Literal["line"] = "line"
    id: Id
    case_id: Id
    target_id: Id  # beam, wall or slab
    value_N_per_mm: Finite


class PointLoad(Frozen):
    kind: Literal["point"] = "point"
    id: Id
    case_id: Id
    target_id: Id  # beam, column or slab
    value_N: Finite
    position_mm: NonNegative | None = None  # from the member start; None at a node


AppliedLoad = Annotated[AreaLoad | LineLoad | PointLoad, Field(discriminator="kind")]


class Loads(Frozen):
    selected_types: tuple[ProjectLoadType, ...] = ("dead", "imposed")
    cases: tuple[LoadCase, ...] = ()
    applied: tuple[AppliedLoad, ...] = ()

    @field_validator("selected_types")
    @classmethod
    def _dead_selected_once(cls, types: tuple[ProjectLoadType, ...]) -> tuple[ProjectLoadType, ...]:
        if "dead" not in types:
            raise ValueError("dead is always selected (self-weight is automatic)")
        if len(set(types)) != len(types):
            raise ValueError("a load type is selected twice")
        return types
