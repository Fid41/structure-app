"""Request and response models for grid and storey editing (spec 09 step 1).

Inputs are in display units (plan lengths in m); the engine converts them to mm in
`grids_storeys.py`, the one place that does. Responses carry the project in internal
units plus an engine-made view in m for the tables, so the UI never converts.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.model.base import Label, Text
from engine.model.geometry import GridAxis, GridType, STOREY_HEIGHT_MAX_mm
from engine.units import mm_to_m

from .project_schemas import ProjectResponse

Metres = Annotated[float, Field(allow_inf_nan=False)]
StoreyHeight_m = Annotated[
    float, Field(gt=0, le=mm_to_m(STOREY_HEIGHT_MAX_mm), allow_inf_nan=False)
]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GridLineIn(_Request):
    """One line: `spacing_m` from the previous line on the same axis (the first from the
    grid origin), or an absolute `offset_m` from the origin. Exactly one of the two."""

    label: Label
    axis: GridAxis
    spacing_m: Metres | None = None
    offset_m: Metres | None = None

    @model_validator(mode="after")
    def _one_position(self) -> Self:
        if (self.spacing_m is None) == (self.offset_m is None):
            raise ValueError(f"line {self.label}: give either spacing_m or offset_m")
        return self


class GridIn(_Request):
    grid_type: GridType = "orthogonal"
    origin_x_m: Metres = 0.0
    origin_y_m: Metres = 0.0
    angle_deg: Metres = 0.0
    lines: list[GridLineIn] = Field(default_factory=list, max_length=200)


class StoreyIn(_Request):
    """A storey's name and height; its level is stacked by the engine."""

    name: Text
    height_m: StoreyHeight_m


class StoreyOrderRequest(_Request):
    ids: list[str] = Field(max_length=500)  # every storey id, lowest storey first


class BaseLevelRequest(_Request):
    base_level_m: Metres


class GridLineOut(BaseModel):
    label: str
    axis: GridAxis
    offset_m: float
    spacing_m: float  # from the previous line on the same axis (the first: from the origin)


class GridOut(BaseModel):
    id: str
    grid_type: GridType
    origin_x_m: float
    origin_y_m: float
    angle_deg: float
    lines: list[GridLineOut]


class StoreyOut(BaseModel):
    id: str
    name: str
    level_m: float
    height_m: float


class GridsStoreysView(BaseModel):
    """Grids and storeys in display units (m), lowest storey first."""

    base_level_m: float
    grids: list[GridOut]
    storeys: list[StoreyOut]


class GridsStoreysResponse(ProjectResponse):
    view: GridsStoreysView
