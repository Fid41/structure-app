"""Structural elements and soil profiles (architecture-context.md §3).

Minimal typed records for storage (unit 3.1). Spec 10 adds placement and editing rules;
new fields arrive through project file migrations.
"""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from engine.model.base import Frozen, Id, Positive, Text

SlabType = Literal["one_way", "two_way"]
FlangeKind = Literal["T", "L"]
FoundationType = Literal["pad", "strip", "combined"]


class Slab(Frozen):
    kind: Literal["slab"] = "slab"
    id: Id
    storey_id: Id
    boundary: tuple[Id, ...] = Field(min_length=1)  # supporting beam / wall ids
    slab_type: SlabType = "two_way"
    thickness_mm: Positive


class BeamFlange(Frozen):
    bf_mm: Positive
    hf_mm: Positive
    flange_kind: FlangeKind = "T"


class Beam(Frozen):
    kind: Literal["beam"] = "beam"
    id: Id
    storey_id: Id
    start_node: Id
    end_node: Id
    b_mm: Positive
    h_mm: Positive
    flange: BeamFlange | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.start_node == self.end_node:
            raise ValueError(f"beam {self.id}: start and end nodes must differ")
        return self


class Column(Frozen):
    kind: Literal["column"] = "column"
    id: Id
    node: Id
    storey_from: Id
    storey_to: Id
    b_mm: Positive
    h_mm: Positive


class Wall(Frozen):
    kind: Literal["wall"] = "wall"
    id: Id
    storey_from: Id
    storey_to: Id
    polyline: tuple[Id, ...] = Field(min_length=2)  # node ids in order
    thickness_mm: Positive
    is_core: bool = False


class Foundation(Frozen):
    kind: Literal["foundation"] = "foundation"
    id: Id
    foundation_type: FoundationType
    supports: tuple[Id, ...] = Field(min_length=1)  # column / wall ids
    soil_ref: Id


Element = Annotated[Slab | Beam | Column | Wall | Foundation, Field(discriminator="kind")]


class SoilProfile(Frozen):
    id: Id
    name: Text
    bearing_capacity_kPa: Positive
    unit_weight_kN_per_m3: Positive
    # Depth below ground of the founding level; None until entered (spec 10 step 1b).
    founding_depth_mm: Positive | None = None
