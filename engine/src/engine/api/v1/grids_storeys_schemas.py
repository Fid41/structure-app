"""Request and response models for grid and storey editing (spec 09 steps 1-2).

Plan lengths (grid spacings, offsets, origin, storey heights) are in the project's
`length_unit`, "mm" (default) or "m" (founder, unit 3.4); levels are always in m. The
engine converts in `grids_storeys.py`, the one place that does. Responses carry the
project in internal units plus an engine-made view in the length unit, with display text
and the unit label, so the UI never converts or formats.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.model.base import Label, Text
from engine.model.geometry import GridAxis, GridType
from engine.model.grid_entry import MAX_BAYS
from engine.model.settings import LengthUnit

from .project_schemas import ProjectResponse

# A length in the project's length unit ("mm" or "m").
Length = Annotated[float, Field(allow_inf_nan=False)]
PositiveLength = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Metres = Annotated[float, Field(allow_inf_nan=False)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GridLineIn(_Request):
    """One line: `spacing` from the previous line on the same axis, or an absolute
    `offset` from the grid origin, in the length unit. Exactly one of the two. The first
    line on an axis given by spacing is at the origin, so its spacing must be 0."""

    label: Label
    axis: GridAxis
    spacing: Length | None = None
    offset: Length | None = None

    @model_validator(mode="after")
    def _one_position(self) -> Self:
        if (self.spacing is None) == (self.offset is None):
            raise ValueError(f"line {self.label}: give either spacing or offset")
        return self


class GridIn(_Request):
    grid_type: GridType = "orthogonal"
    origin_x: Length = 0.0
    origin_y: Length = 0.0
    angle_deg: Metres = 0.0
    lines: list[GridLineIn] = Field(default_factory=list, max_length=200)


class AddLinesRequest(_Request):
    """Append lines after the last line on `axis`, labelled by the engine. Three forms:

    - neither `text` nor `spacing`: the first line of an empty axis, at the grid origin;
    - `spacing` alone: one line at that spacing after the last (the axis has lines);
    - bays: `text` as typed in the quick entry ("5 × 6000" in mm, "5 × 6.0" in m) or
      `spacing` with `count`; on an empty axis the origin line comes first (5 bays =
      6 lines).

    Lengths are in the project's length unit. `label` replaces the suggested label and is
    allowed only when one line is added.
    """

    axis: GridAxis
    text: str | None = Field(default=None, max_length=64)
    count: int | None = Field(default=None, ge=1, le=MAX_BAYS)
    spacing: Length | None = None
    label: Label | None = None

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        if self.text is not None and self.spacing is not None:
            raise ValueError("give text or spacing, not both")
        if self.spacing is None and self.text is None and self.count is not None:
            raise ValueError("count goes with spacing")
        if self.text is not None and self.count is not None:
            raise ValueError("count goes with spacing, not with text")
        return self


class StoreyIn(_Request):
    """A storey's name and height (length unit); its level is stacked by the engine."""

    name: Text
    height: PositiveLength


class StoreyOrderRequest(_Request):
    ids: list[str] = Field(max_length=500)  # every storey id, lowest storey first


class BaseLevelRequest(_Request):
    base_level_m: Metres  # levels are always in m


class GridLineOut(BaseModel):
    label: str
    axis: GridAxis
    offset: float  # length unit
    spacing: float | None  # from the previous line on the axis; None for the first line
    offset_text: str  # "6000" (mm) / "6.000" (m): engine display text, printed as given
    spacing_text: str | None


class NextLabels(BaseModel):
    """Suggested label for the next line on each axis; None when there is none."""

    x: str | None
    y: str | None


class GridOut(BaseModel):
    id: str
    grid_type: GridType
    origin_x: float
    origin_y: float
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
    height: float  # length unit
    level_text: str  # m, drawing convention: "±0.000", "+3.500", true minus before "1.200"
    height_text: str


class GridsStoreysView(BaseModel):
    """Grids and storeys in the length unit (levels in m), lowest storey first."""

    length_unit: LengthUnit
    length_unit_label: str  # field suffix and table header unit: "mm" or "m"
    bay_entry_example: str  # "5 × 6000" (mm) / "5 × 6.0" (m)
    base_level_m: float
    base_level_text: str
    grids: list[GridOut]
    storeys: list[StoreyOut]


class GridsStoreysResponse(ProjectResponse):
    view: GridsStoreysView
