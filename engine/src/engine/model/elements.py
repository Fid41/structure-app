"""Structural elements and soil profiles (architecture-context.md §3).

Minimal typed records for storage (unit 3.1). Spec 10 adds placement and editing rules;
new fields arrive through project file migrations.
"""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM, BarArrangement
from engine.model.base import Frozen, Id, Positive, Text, WholeMm, WholeMmOrZero

# "irregular": a non-rectangular panel (unit 3.7); design refuses it (spec 19).
SlabType = Literal["one_way", "two_way", "irregular"]
FlangeKind = Literal["T", "L"]
FoundationType = Literal["pad", "strip", "combined", "strap"]
# Side of a column on a site boundary, in the plan axes of the column's grid (founder, spec 22
# step 2c): the boundary lies beyond the column on that side.
BoundarySide = Literal["+x", "-x", "+y", "-y"]
AllowableBasis = Literal["gross", "net"]


CantileverSide = Literal["left", "right"]


class SlabCantilever(Frozen):
    """A cantilever slab off one beam (unit 3.7, founder): the full beam length, from the
    beam's outer face out by the clear projection (as dimensioned on architectural
    drawings), on the beam's left or right (start to end)."""

    projection_mm: Positive
    side: CantileverSide


EdgeCondition = Literal["continuous", "discontinuous"]


class EdgeOverride(Frozen):
    """The engineer's edge condition for the panel side a boundary member lies on (spec 19
    step 2, founder); it replaces the detected condition of that side."""

    member_id: Id
    condition: EdgeCondition


class Slab(Frozen):
    kind: Literal["slab"] = "slab"
    id: Id
    storey_id: Id
    boundary: tuple[Id, ...] = Field(min_length=1)  # supporting beam / wall ids
    slab_type: SlabType = "two_way"
    thickness_mm: WholeMm
    cantilever: SlabCantilever | None = None
    edge_overrides: tuple[EdgeOverride, ...] = ()

    @model_validator(mode="after")
    def _cantilever(self) -> Self:
        if self.cantilever is not None and (len(self.boundary) != 1 or self.slab_type != "one_way"):
            raise ValueError("a cantilever slab is one-way and spans from one beam")
        members = [o.member_id for o in self.edge_overrides]
        if self.cantilever is not None and members:
            raise ValueError("a cantilever slab has no edge overrides")
        if len(set(members)) != len(members):
            raise ValueError("an edge override is given twice for one member")
        if outside := [m for m in members if m not in self.boundary]:
            raise ValueError(f"edge override for {', '.join(outside)}: not on the slab boundary")
        return self


MAX_BARS_IN_LAYER = 12  # practice limit on bars in one layer
MAX_LINK_LEGS = 8  # practice limit (as the project setting)


def _bar_size(value: float) -> float:
    if value not in BAR_DIAMETERS_MM:
        allowed = ", ".join(f"{d:g}" for d in BAR_DIAMETERS_MM)
        raise ValueError(f"bar size must be one of {allowed} mm, got {value:g}")
    return value


class BeamFlange(Frozen):
    bf_mm: WholeMm
    hf_mm: WholeMm
    flange_kind: FlangeKind = "T"


BarSize = Annotated[
    float, Field(json_schema_extra={"enum": list(BAR_DIAMETERS_MM)}), AfterValidator(_bar_size)
]


class BarChoice(Frozen):
    """The engineer's tension bars for one place (spec 18 step 2; step 4): `count` corner
    bars of `diameter_mm` in the layer at the tension face, optionally `extra_count` smaller
    bars of `extra_diameter_mm` between them, and optionally a second layer. Labelled with the
    project's bar mark; checked by the design, never replaced. Files from before step 4
    (count and size only) read unchanged."""

    count: Annotated[int, Field(ge=2, le=MAX_BARS_IN_LAYER)]
    diameter_mm: BarSize
    extra_count: Annotated[int, Field(ge=0, le=MAX_BARS_IN_LAYER)] = 0
    extra_diameter_mm: BarSize | None = None
    layer2: "BarChoice | None" = None

    @model_validator(mode="after")
    def _layout(self) -> Self:
        try:
            self.arrangement()
        except DesignInputError as error:
            raise ValueError(str(error)) from error
        return self

    @classmethod
    def of(cls, bars: BarArrangement) -> "BarChoice":
        return cls(
            count=bars.count,
            diameter_mm=bars.diameter_mm,
            extra_count=bars.extra_count,
            extra_diameter_mm=bars.extra_mm or None,
            layer2=None if bars.layer2 is None else cls.of(bars.layer2),
        )

    def arrangement(self) -> BarArrangement:
        return BarArrangement(
            self.count,
            self.diameter_mm,
            self.extra_count,
            self.extra_diameter_mm or 0.0,
            None if self.layer2 is None else self.layer2.arrangement(),
        )


class BeamBars(Frozen):
    """Per-beam tension bar overrides: bottom bars of its span(s), top bars over the support
    at its start and at its end. None = automatic selection."""

    bottom: BarChoice | None = None
    top_start: BarChoice | None = None
    top_end: BarChoice | None = None


# How the beam's end was drawn (spec 10 step 2d, founder): "free" for a typed length off any
# snap. Whether the beam is a cantilever is worked out from this and the supports
# (`validation/cantilevers.py`).
EndCondition = Literal["supported", "free"]


class Beam(Frozen):
    kind: Literal["beam"] = "beam"
    id: Id
    storey_id: Id
    start_node: Id
    end_node: Id
    b_mm: WholeMm
    h_mm: WholeMm
    flange: BeamFlange | None = None
    end_condition: EndCondition = "supported"
    # engineer's choices (spec 18 step 2): part of the beam's inputs, so a change marks it
    bars: BeamBars | None = None
    link_legs: Annotated[int, Field(ge=2, le=MAX_LINK_LEGS)] | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.start_node == self.end_node:
            raise ValueError(f"beam {self.id}: start and end nodes must differ")
        return self


# A rectangle looks the same after a half turn, so column angles are kept in (-90°, 90°].
COLUMN_ANGLE_MIN_deg = -90.0
COLUMN_ANGLE_MAX_deg = 90.0


COLUMN_BAR_COUNTS = (4, 6, 8, 12)  # symmetric layouts (founder, spec 20)
COLUMN_MIN_BAR_MM = 12.0  # BS 8110 cl. 3.12.5.3 / EC2 cl. 9.5.2(1): the hard minimum


class StoreyBars(Frozen):
    """The engineer's column bars on one storey (founder, spec 20 step 2: steel steps down the
    height): count and size, checked by the design, never replaced."""

    storey_id: Id
    count: Literal[4, 6, 8, 12]
    diameter_mm: BarSize

    @model_validator(mode="after")
    def _minimum(self) -> Self:
        if self.diameter_mm < COLUMN_MIN_BAR_MM:
            raise ValueError(f"column bars must be at least {COLUMN_MIN_BAR_MM:g} mm")
        return self


class StoreyLink(Frozen):
    """The engineer's column link size on one storey (spec 20 step 2)."""

    storey_id: Id
    link_mm: Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Column(Frozen):
    """`b_mm` runs along the column's own x axis, turned `angle_deg` anticlockwise from plan
    x; `h_mm` across it (spec 10 step 2a, founder)."""

    kind: Literal["column"] = "column"
    id: Id
    node: Id
    storey_from: Id
    storey_to: Id
    b_mm: WholeMm
    h_mm: WholeMm
    angle_deg: Annotated[
        float, Field(gt=COLUMN_ANGLE_MIN_deg, le=COLUMN_ANGLE_MAX_deg, allow_inf_nan=False)
    ] = 0.0
    # per storey (founder, spec 20 step 2); a storey not listed is Auto
    bars: tuple[StoreyBars, ...] = ()
    link_mm: tuple[StoreyLink, ...] = ()
    boundary_side: BoundarySide | None = None  # at a site boundary (spec 22 step 2c)

    @model_validator(mode="after")
    def _one_per_storey(self) -> Self:
        for name, items in (("bars", self.bars), ("link_mm", self.link_mm)):
            storeys = [i.storey_id for i in items]
            if len(storeys) != len(set(storeys)):
                raise ValueError(f"{self.id}: {name} given twice for one storey")
        return self

    def bars_on(self, storey_id: str) -> StoreyBars | None:
        return next((b for b in self.bars if b.storey_id == storey_id), None)

    def link_on(self, storey_id: str) -> float | None:
        return next((k.link_mm for k in self.link_mm if k.storey_id == storey_id), None)


class Wall(Frozen):
    kind: Literal["wall"] = "wall"
    id: Id
    storey_from: Id
    storey_to: Id
    polyline: tuple[Id, ...] = Field(min_length=2)  # node ids in order
    thickness_mm: WholeMm
    is_core: bool = False


class FoundationSize(Frozen):
    """The engineer's foundation dimensions (spec 22 step 1a): each one given is checked by
    the design, never replaced; one left out (None) is chosen by the design. Length runs
    along the column's own x axis, width along its y axis."""

    length_mm: WholeMm | None = None
    width_mm: WholeMm | None = None
    thickness_mm: WholeMm | None = None


class SpacedBars(Frozen):
    """Bars at a spacing ("Y16 @ 200"), checked by the design, never replaced."""

    diameter_mm: BarSize
    spacing_mm: WholeMm


class FoundationBars(Frozen):
    """The engineer's bottom bars each way (spec 22 step 1a): x bars run along the length,
    y bars along the width; None is chosen by the design."""

    x: SpacedBars | None = None
    y: SpacedBars | None = None


class StrapBeam(Frozen):
    """The engineer's strap beam size (spec 22 step 2c): each one given is checked."""

    b_mm: WholeMm | None = None
    h_mm: WholeMm | None = None


class Foundation(Frozen):
    """Pad: one column; combined: two columns; strap: a boundary column (first) and an
    interior column; strip: one or more walls. Every support
    reaches the lowest storey and sits on one foundation only (`Project` checks, spec 10
    step 4). Plan size and thickness come from design (spec 22) unless the engineer gives
    them (`size`, `bars`: checked, never replaced). A strap's `size` and `bars` are its
    boundary pad's; `interior_size` and `interior_bars` its interior pad's (strap only)."""

    kind: Literal["foundation"] = "foundation"
    id: Id
    foundation_type: FoundationType
    supports: tuple[Id, ...] = Field(min_length=1)  # column / wall ids
    soil_ref: Id
    size: FoundationSize | None = None
    bars: FoundationBars | None = None
    strap_beam: StrapBeam | None = None
    interior_size: FoundationSize | None = None
    interior_bars: FoundationBars | None = None


Element = Annotated[Slab | Beam | Column | Wall | Foundation, Field(discriminator="kind")]


class SoilProfile(Frozen):
    id: Id
    name: Text
    bearing_capacity_kPa: Positive
    unit_weight_kN_per_m3: Positive
    # Depths below the base level of the lowest storey; None until entered (spec 10
    # step 4). One layer for now (layered profiles later).
    founding_depth_mm: WholeMm | None = None
    groundwater_depth_mm: WholeMmOrZero | None = None
    # Whether the allowable bearing pressure is gross (total pressure under the foundation,
    # the conservative default) or net (over the overburden removed) (spec 22, founder).
    allowable_basis: AllowableBasis = "gross"
