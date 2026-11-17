"""Request and response models for grid and storey editing (spec 09 step 1).

Inputs are in display units (plan lengths in m); the engine converts them to mm in
`grids_storeys.py`, the one place that does. Responses carry the project in internal
units plus an engine-made view in m for the tables, so the UI never converts.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.model.base import Label, Text
from engine.model.geometry import GridAxis, GridType, STOREY_HEIGHT_MAX_mm
from engine.model.grid_entry import MAX_BAYS
from engine.units import mm_to_m

from .project_schemas import ProjectResponse

Metres = Annotated[float, Field(allow_inf_nan=False)]
StoreyHeight_m = Annotated[
    float, Field(gt=0, le=mm_to_m(STOREY_HEIGHT_MAX_mm), allow_inf_nan=False)
]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GridLineIn(_Request):
    """One line: `spacing_m` from the previous line on the same axis, or an absolute
    `offset_m` from the grid origin. Exactly one of the two. The first line on an axis
    given by spacing is at the origin, so its spacing must be 0 (founder, unit 3.4)."""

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


class AddLinesRequest(_Request):
    """Append lines after the last line on `axis`, labelled by the engine. Three forms:

    - neither `text` nor `spacing_m`: the first line of an empty axis, at the grid origin;
    - `spacing_m` alone: one line at that spacing after the last (the axis has lines);
    - bays: `text` as typed in the quick entry ("5 × 6.0", "5x6", "6.0") or `spacing_m`
      with `count`; on an empty axis the origin line comes first ("5 × 6.0" = 6 lines).

    `label` replaces the suggested label and is allowed only when one line is added.
    """

    axis: GridAxis
    text: str | None = Field(default=None, max_length=64)
    count: int | None = Field(default=None, ge=1, le=MAX_BAYS)
    spacing_m: Metres | None = None
    label: Label | None = None

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        if self.text is not None and self.spacing_m is not None:
            raise ValueError("give text or spacing_m, not both")
        if self.spacing_m is None and self.text is None and self.count is not None:
            raise ValueError("count goes with spacing_m")
        if self.text is not None and self.count is not None:
            raise ValueError("count goes with spacing_m, not with text")
        return self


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
    spacing_m: float | None  # from the previous line on the axis; None for the first line
    offset_text: str  # "6.000": display text from the engine; the UI prints it as given
    spacing_text: str | None


class NextLabels(BaseModel):
    """Suggested label for the next line on each axis; None when there is none."""

    x: str | None
    y: str | None


class GridOut(BaseModel):
    id: str
    grid_type: GridType
    origin_x_m: float
    origin_y_m: float
    angle_deg: float
    origin_x_text: str
    origin_y_text: str
    angle_text: str
    lines: list[GridLineOut]
    next_labels: NextLabels


class StoreyOut(BaseModel):
    id: str
    name: str
    level_m: float
    height_m: float
    level_text: str  # drawing convention: "±0.000", "+3.500", true minus before "1.200"
    height_text: str


class GridsStoreysView(BaseModel):
    """Grids and storeys in display units (m), lowest storey first."""

    base_level_m: float
    base_level_text: str
    grids: list[GridOut]
    storeys: list[StoreyOut]


class GridsStoreysResponse(ProjectResponse):
    view: GridsStoreysView
