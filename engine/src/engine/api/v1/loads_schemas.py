"""Schemas for the project loads endpoints (spec 14). Factors are dimensionless; the
working text is the code's own (`LoadFactor.describe`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.codes.base import LimitState, LoadFactor, LoadType
from engine.loads.combinations import CombinationRow
from engine.model.loads import LOAD_TYPE_NAMES, ProjectLoadType, WallLoadMode


class LoadTypeOut(BaseModel):
    id: ProjectLoadType
    name: str
    code_action: LoadType  # combined as this code action
    selected: bool
    required: bool  # dead: always selected (self-weight is automatic)


class FactorOut(BaseModel):
    load_type: ProjectLoadType
    name: str
    adverse: float
    beneficial: float
    text: str  # e.g. "γQ·ψ0 = 1.5 × 0.5 = 0.75"

    @classmethod
    def from_domain(cls, load_type: ProjectLoadType, factor: LoadFactor) -> "FactorOut":
        return cls(
            load_type=load_type,
            name=LOAD_TYPE_NAMES[load_type],
            adverse=factor.adverse,
            beneficial=factor.beneficial,
            text=factor.describe(),
        )


class CombinationOut(BaseModel):
    name: str
    limit_state: LimitState
    clause: str
    factors: list[FactorOut]

    @classmethod
    def from_domain(cls, row: CombinationRow) -> "CombinationOut":
        return cls(
            name=row.name,
            limit_state=row.limit_state,
            clause=row.clause,
            factors=[FactorOut.from_domain(t, f) for t, f in row.factors],
        )


class LoadCombinationsResponse(BaseModel):
    code_label: str
    load_types: list[LoadTypeOut]
    concrete_unit_weight_kN_per_m3: float
    concrete_unit_weight_is_default: bool  # True: the design code's default
    concrete_unit_weight_code_default_kN_per_m3: float  # what the code gives (VERIFY there)
    combinations: list[CombinationOut]


# --- load commands (spec 14 step 1b): values in kN/m², kN/m, kN; positions and wall heights
# in the project length unit; thicknesses in mm. The engine converts.

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Ids = Annotated[list[str], Field(min_length=1)]


class _LoadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PresetItemIn(_LoadRequest):
    load_type: ProjectLoadType
    value_kN_per_m2: Positive


class WallLoadIn(_LoadRequest):
    mode: WallLoadMode
    height: Positive  # project length unit
    thickness_mm: Positive | None = None
    unit_weight_kN_per_m3: Positive | None = None
    weight_kN_per_m2: Positive | None = None
    openings_percent: Annotated[float, Field(ge=0, lt=100, allow_inf_nan=False)] = 0.0


class SetLoadTypes(_LoadRequest):
    type: Literal["set_load_types"]
    selected: list[ProjectLoadType]


class AddAreaLoads(_LoadRequest):
    type: Literal["add_area_loads"]
    slab_ids: Ids
    load_type: ProjectLoadType
    value_kN_per_m2: float
    description: str = ""


class AddLineLoads(_LoadRequest):
    type: Literal["add_line_loads"]
    target_ids: Ids  # beams, or cantilever slabs (a line load along the free edge)
    load_type: ProjectLoadType
    value_kN_per_m: float | None = None
    wall: WallLoadIn | None = None
    description: str = ""


class AddPointLoad(_LoadRequest):
    type: Literal["add_point_load"]
    target_id: str
    load_type: ProjectLoadType
    value_kN: float
    position: float | None = None  # beam: from its start, project length unit
    storey_id: str | None = None  # column: the storey it is applied at
    description: str = ""


class EditLoads(_LoadRequest):
    type: Literal["edit_loads"]
    ids: Ids
    value: float | None = None  # kN/m², kN/m or kN: the loads' own unit (one kind)
    description: str | None = None


class DeleteLoads(_LoadRequest):
    type: Literal["delete_loads"]
    ids: Ids


class AddPreset(_LoadRequest):
    type: Literal["add_preset"]
    name: str
    items: Annotated[list[PresetItemIn], Field(min_length=1)]


class EditPreset(_LoadRequest):
    type: Literal["edit_preset"]
    id: str
    name: str | None = None
    items: Annotated[list[PresetItemIn], Field(min_length=1)] | None = None


class DeletePreset(_LoadRequest):
    type: Literal["delete_preset"]
    id: str


class ApplyPreset(_LoadRequest):
    type: Literal["apply_preset"]
    id: str
    slab_ids: Ids


class ReapplyPreset(_LoadRequest):
    type: Literal["reapply_preset"]
    id: str
    dry_run: bool = False  # true: the preview only, nothing changes


LoadCommand = (
    SetLoadTypes
    | AddAreaLoads
    | AddLineLoads
    | AddPointLoad
    | EditLoads
    | DeleteLoads
    | AddPreset
    | EditPreset
    | DeletePreset
    | ApplyPreset
    | ReapplyPreset
)


class PresetPreviewOut(BaseModel):
    preset_id: str
    slabs: list[str]  # slabs whose loads from the preset are replaced
    removed: list[str]  # loads removed
    added: int  # loads added


# --- GET /project/loads ------------------------------------------------------------------


class LoadOut(BaseModel):
    id: str
    kind: Literal["area", "line", "point"]
    load_type: ProjectLoadType
    load_type_name: str
    target_id: str
    value: float  # in `unit`
    unit: Literal["kN/m²", "kN/m", "kN"]
    value_text: str  # "1.50"
    description: str
    preset_id: str | None
    position: float | None  # beam point load, project length unit
    position_text: str | None
    storey_id: str | None


class PresetItemOut(BaseModel):
    load_type: ProjectLoadType
    name: str
    value_kN_per_m2: float
    value_text: str


class PresetOut(BaseModel):
    id: str
    name: str
    items: list[PresetItemOut]
    used_by: list[str]  # slabs with loads copied from it


class WallLoadOut(BaseModel):
    mode: WallLoadMode
    height: float  # project length unit
    thickness_mm: float | None
    unit_weight_kN_per_m3: float | None
    weight_kN_per_m2: float | None
    openings_percent: float


class LoadTextsOut(BaseModel):
    all: str | None  # "G 1.50 · Q 2.00 kN/m²"
    dead: str | None  # "Gk 1.00 kN/m²"
    superimposed_dead: str | None
    imposed: str | None
    roof_imposed: str | None


class PlanPointOut(BaseModel):
    x_mm: float
    y_mm: float


class SlabLoadsOut(BaseModel):
    slab_id: str
    storey_id: str
    label_point: PlanPointOut
    has_imposed: bool
    texts: LoadTextsOut


class BeamLoadsOut(BaseModel):
    beam_id: str
    storey_id: str
    start: PlanPointOut
    end: PlanPointOut
    text_angle_deg: float
    texts: LoadTextsOut


class PointLoadMarkOut(BaseModel):
    load_id: str
    target_id: str
    storey_id: str
    load_type: ProjectLoadType
    at: PlanPointOut
    text: str


class LoadsPlanOut(BaseModel):
    """Loads drawn on the plan (spec 14 step 2c): world mm, engine text."""

    slabs: list[SlabLoadsOut]
    beams: list[BeamLoadsOut]
    points: list[PointLoadMarkOut]


class LoadsResponse(BaseModel):
    selected_types: list[ProjectLoadType]
    length_unit_label: str
    loads: list[LoadOut]
    presets: list[PresetOut]
    wall_helper_last: WallLoadOut | None
    plan: LoadsPlanOut
