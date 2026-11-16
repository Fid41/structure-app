"""Load cases and applied loads (architecture-context.md §3). Spec 14 adds the load UI.

Values are characteristic, in N and mm (architecture-context.md §2.6).
"""

from typing import Annotated, Literal

from pydantic import Field

from engine.codes.base import LoadType
from engine.model.base import Finite, Frozen, Id, NonNegative, Text


class LoadCase(Frozen):
    id: Id
    name: Text
    load_type: LoadType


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
    selected_types: tuple[LoadType, ...] = ("dead", "imposed")
    cases: tuple[LoadCase, ...] = ()
    applied: tuple[AppliedLoad, ...] = ()
