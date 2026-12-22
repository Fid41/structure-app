"""Request and response models for POST /api/v1/commands (spec 10 step 1b).

Plan points (`x`, `y`) are in the project's length unit and converted to mm by the engine
(typed entry); `x_mm`, `y_mm` are world mm as the engine sent them (canvas snaps);
section sizes are always mm (their field names say so); soil depths are in the project
length unit.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from engine.model.elements import AllowableBasis, BeamFlange, FoundationType, SlabType

from .drawing_edit_schemas import DrawingCommand
from .grids_storeys_schemas import ModelResponse
from .loads_schemas import LoadCommand, PresetPreviewOut

Finite = Annotated[float, Field(allow_inf_nan=False)]
Size = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Ids = Annotated[list[str], Field(min_length=1)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PointIn(_Request):
    x: Finite
    y: Finite


class PlanPointMmIn(_Request):
    """A plan point in world mm, as the engine sent it (canvas snaps): no conversion."""

    x_mm: Finite
    y_mm: Finite


class NodeIn(_Request):
    node: str = Field(min_length=1)


Location = PointIn | PlanPointMmIn | NodeIn


class GridLineRefIn(_Request):
    grid_id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class FreeEndIn(_Request):
    """A free beam end (cantilever tip, spec 10 step 2d): `length` in the project length
    unit from the start point, toward the world-mm point (`toward_x_mm`, `toward_y_mm`),
    or along grid line `along` (through the start point) in that point's sense."""

    toward_x_mm: Finite
    toward_y_mm: Finite
    length: Size
    along: GridLineRefIn | None = None


class AddColumn(_Request):
    type: Literal["add_column"]
    at: Location
    storey_from: str
    storey_to: str | None = None  # None: the column spans `storey_from` only
    b_mm: Size | None = None  # None: the project's default size
    h_mm: Size | None = None
    angle_deg: Finite | None = None  # None: the angle of the grid the column sits on


class AddBeam(_Request):
    type: Literal["add_beam"]
    storey_id: str
    start: Location
    end: Location | FreeEndIn
    b_mm: Size | None = None
    h_mm: Size | None = None
    flange: BeamFlange | None = None


class AddSlab(_Request):
    """A slab in a panel (unit 3.7): `at`, a point inside it (world mm from the canvas, or
    the project unit), or `boundary`, its beam / wall ids. Exactly one of the two. The type
    defaults to the panel's suggestion; a boundary must close exactly one panel."""

    type: Literal["add_slab"]
    storey_id: str
    at: PointIn | PlanPointMmIn | None = None
    boundary: Ids | None = None
    slab_type: SlabType | None = None
    thickness_mm: Size | None = None

    @model_validator(mode="after")
    def _one_way_to_pick(self) -> Self:
        if (self.at is None) == (self.boundary is None):
            raise ValueError("give at (a point inside the panel) or boundary, not both")
        return self


class AddCantileverSlab(_Request):
    """A cantilever slab along beam `support` (spec 10 step 3c): `projection` in the project
    length unit, clear of the beam's outer face, on the side of the world-mm point
    (`toward_x_mm`, `toward_y_mm`), the cursor."""

    type: Literal["add_cantilever_slab"]
    storey_id: str
    support: str = Field(min_length=1)
    projection: Size
    toward_x_mm: Finite
    toward_y_mm: Finite
    thickness_mm: Size | None = None


class AddWall(_Request):
    type: Literal["add_wall"]
    storey_from: str
    storey_to: str | None = None
    points: Annotated[list[Location], Field(min_length=2)]
    thickness_mm: Size | None = None
    is_core: bool = False


class AddFoundation(_Request):
    """Pad: one column (several columns give one pad each, in one command); combined: two
    columns; strip: walls."""

    type: Literal["add_foundation"]
    foundation_type: FoundationType
    supports: Ids  # column / wall ids
    soil_ref: str


class CombinePads(_Request):
    """Two pads on the same soil become one combined footing (spec 22 step 2d)."""

    type: Literal["combine_pads"]
    ids: Ids


class UseStrap(_Request):
    """A boundary column's pad (and its interior partner's) become a strap footing."""

    type: Literal["use_strap"]
    id: str


class MoveColumn(_Request):
    type: Literal["move_column"]
    id: str
    to: Location


class RotateColumns(_Request):
    """Turn columns by 90° anticlockwise."""

    type: Literal["rotate_columns"]
    ids: Ids


class SetProperty(_Request):
    """Set one field on every listed element (multi-select edit)."""

    type: Literal["set_property"]
    ids: Ids
    field: str
    value: JsonValue


class DeleteElements(_Request):
    """Delete elements with their dependents; `dry_run` only lists what would go."""

    type: Literal["delete_elements"]
    ids: Ids
    dry_run: bool = False


class SoilFields(_Request):
    """Depths below the base level of the lowest storey, in the project length unit; the
    engine stores whole mm (spec 10 step 4, founder)."""

    name: str
    bearing_capacity_kPa: Size
    unit_weight_kN_per_m3: Size
    founding_depth: Size | None = None
    groundwater_depth: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    allowable_basis: AllowableBasis = "gross"


Depth = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class AddSoil(SoilFields):
    type: Literal["add_soil"]


class EditSoil(_Request):
    """Change only the fields sent (spec 10 step 4b, founder): a field left out keeps its
    value; null clears a depth. Name, bearing pressure and unit weight cannot be cleared."""

    type: Literal["edit_soil"]
    id: str
    name: str | None = None
    bearing_capacity_kPa: Size | None = None
    unit_weight_kN_per_m3: Size | None = None
    founding_depth: Size | None = None
    groundwater_depth: Depth | None = None
    allowable_basis: AllowableBasis | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        sent = self.model_fields_set - {"type", "id"}
        if not sent:
            raise ValueError("give at least one field to change")
        for required in (
            "name",
            "bearing_capacity_kPa",
            "unit_weight_kN_per_m3",
            "allowable_basis",
        ):
            if required in sent and getattr(self, required) is None:
                raise ValueError(f"{required} cannot be cleared")
        return self


class CopyStorey(_Request):
    """Copy the source storey's columns, walls, beams and slabs to the targets in one
    undoable command (spec 10 step 5); `dry_run` only reports what would be copied."""

    type: Literal["copy_storey"]
    source: str
    targets: Ids
    dry_run: bool = False


class DeleteSoil(_Request):
    type: Literal["delete_soil"]
    id: str


Command = Annotated[
    AddColumn
    | AddBeam
    | AddSlab
    | AddCantileverSlab
    | AddWall
    | AddFoundation
    | CombinePads
    | UseStrap
    | MoveColumn
    | RotateColumns
    | SetProperty
    | DeleteElements
    | AddSoil
    | EditSoil
    | DeleteSoil
    | CopyStorey
    | LoadCommand
    | DrawingCommand,
    Field(discriminator="type"),
]


class DeletePreviewOut(BaseModel):
    elements: list[str]  # the ids asked for
    dependents: list[str]  # slabs and foundations deleted with them
    loads: list[str]  # applied loads on any of them
    warnings: list[str] = []  # "B7 will become an unsupported cantilever" (not deleted)


class CopiedOut(BaseModel):
    id: str
    source_id: str
    storey_id: str


class SkippedOut(BaseModel):
    source_id: str
    storey_id: str
    reason: str  # "already there", "overlaps", "no closed panel", "no back slab", ...
    detail: str  # "overlaps B9": printed as given


class CopyReportOut(BaseModel):
    copied: list[CopiedOut]
    skipped: list[SkippedOut]
    summary_text: str  # "12 copied, 3 skipped: already there"


class CommandResponse(ModelResponse):
    created: list[str]  # ids the command made (empty for edits and deletes)
    preview: DeletePreviewOut | None = None  # set for a dry-run delete; nothing changed
    copy_report: CopyReportOut | None = None  # set for copy_storey (dry run or not)
    preset_preview: PresetPreviewOut | None = None  # set for a dry-run reapply_preset
