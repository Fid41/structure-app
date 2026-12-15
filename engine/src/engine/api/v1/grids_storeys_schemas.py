"""Request and response models for grid and storey editing (spec 09 steps 1-2).

Plan lengths (grid spacings, offsets, origin, storey heights) are in the project's
`length_unit`, "mm" (default) or "m" (founder, unit 3.4); levels are always in m. The
engine converts in `grids_storeys.py`, the one place that does. Responses carry the
project in internal units plus an engine-made view in the length unit, with display text
and the unit label, so the UI never converts or formats.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.model.base import Label, Text
from engine.model.elements import AllowableBasis, FoundationType, SlabType
from engine.model.geometry import GridAxis, GridType
from engine.model.grid_entry import MAX_BAYS
from engine.model.grid_geometry import DimensionKind
from engine.model.panels import PanelShape
from engine.model.project import ElementStatus
from engine.model.settings import LengthUnit
from engine.model.tree import NodeIcon, NodeKind

from .plan_schemas import ExtentOut, PointOut
from .project_schemas import ProjectResponse
from .underlays_schemas import UnderlayOut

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


class GridVisibilityRequest(_Request):
    visible: bool


class TreeExpandedRequest(_Request):
    """The model tree nodes shown expanded (keys from the view's tree; unknown keys are
    dropped). A view setting saved with the project (unit 3.5d)."""

    expanded: list[str] = Field(max_length=10_000)


class StoreyOrderRequest(_Request):
    ids: list[str] = Field(max_length=500)  # every storey id, lowest storey first


class BaseLevelRequest(_Request):
    base_level_m: Metres  # levels are always in m


class VectorOut(BaseModel):
    """A unit direction in plan, y up."""

    x: float
    y: float


class GridLineOut(BaseModel):
    label: str
    axis: GridAxis
    offset: float  # length unit
    spacing: float | None  # from the previous line on the axis; None for the first line
    offset_text: str  # "6000" (mm) / "6.000" (m): engine display text, printed as given
    spacing_text: str | None
    start: PointOut  # world mm; bubbles at both ends
    end: PointOut
    direction: VectorOut  # start to end


class DimensionRowOut(BaseModel):
    """A dimension string of one grid axis: the bay chain (row 0) or the overall (row 1).

    Anchors are the lines' start points; the UI draws the row `outward` from them by a
    screen distance outside the bubbles, with `texts[i]` between anchors i and i + 1.
    """

    axis: GridAxis
    kind: DimensionKind
    row: int
    points: list[PointOut]
    texts: list[str]  # length unit, engine display text
    direction: VectorOut
    outward: VectorOut
    text_angle_deg: float  # anticlockwise in plan, readable (-90, 90]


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
    dimensions: list[DimensionRowOut]
    visible: bool  # eye toggle in the model tree (view setting, unit 3.5c)
    extent: ExtentOut | None  # this grid's line ends (zoom to the grid); None without lines
    tree_text: str  # "G1 · orthogonal" / "G2 · skewed 30.000°"


class ElementCounts(BaseModel):
    """Elements on one storey (columns and walls on every storey they span)."""

    columns: int
    beams: int
    slabs: int
    walls: int


class StoreyOut(BaseModel):
    id: str
    name: str
    level_m: float
    height: float  # length unit
    level_text: str  # m, drawing convention: "±0.000", "+3.500", true minus before "1.200"
    height_text: str
    element_counts: ElementCounts
    bottom_mm: float  # world mm (3D view, spec 13): the storey's level
    top_mm: float  # level + height


class CursorFormat(BaseModel):
    """How the canvas prints the cursor position: world mm / `mm_per_unit`, fixed to
    `decimals`, then `unit_label` (project length unit, founder unit 3.5)."""

    mm_per_unit: float
    decimals: int
    unit_label: str


class LineRefOut(BaseModel):
    grid_id: str
    line_label: str


class IntersectionOut(BaseModel):
    """A grid intersection to snap to (spec 09 step 4): within a grid, or between two
    visible grids where both drawn lines meet; `sources` are every line through it."""

    point: PointOut
    label: str  # "B/2" / "G1 B × G2 Q"
    sources: list[LineRefOut]


class TreeNodeOut(BaseModel):
    """A model explorer node (unit 3.5d); see engine/model/tree.py."""

    key: str
    kind: NodeKind
    icon: NodeIcon
    label: str
    detail: str | None
    count: int | None
    select_key: str | None
    storey_id: str | None
    visible: bool | None
    children: list["TreeNodeOut"]


class ColumnPlanOut(BaseModel):
    """A column on the plan (world mm): drawn on every storey in `storey_ids`."""

    id: str
    label: str
    label_text: str  # "C1": printed as given
    size_text: str  # "230×230" (b × h, whole mm): printed below the label
    node: str
    storey_ids: list[str]  # every storey it spans, lowest first
    centre: PointOut
    b_mm: float
    h_mm: float
    angle_deg: float  # b along the column's x axis, anticlockwise from plan x
    outline: list[PointOut]  # 4 corners, anticlockwise
    status: ElementStatus


class BeamBarsTextOut(BaseModel):
    bottom: str | None
    top_start: str | None
    top_end: str | None


class BeamPlanOut(BaseModel):
    """A beam on the plan (world mm), drawn on its own storey."""

    id: str
    label: str
    label_text: str  # "B1"
    size_text: str  # "230×450" (b × h, whole mm): printed after the label, along the beam
    storey_id: str
    start_node: str
    end_node: str
    start: PointOut
    end: PointOut
    b_mm: float
    h_mm: float
    outline: list[PointOut]  # 4 corners: start-right, end-right, end-left, start-left
    label_point: PointOut
    text_angle_deg: float  # kept readable, (-90, 90]
    status: ElementStatus
    is_cantilever: bool  # free end not held by a column or wall (spec 10 step 2d)
    free_end: PointOut | None  # the cantilever tip, for the open-end marker
    note_text: str | None  # "(cant.)": printed after the label and size
    # the engineer's bars as typed labels ("3Y25 / 2Y16 (2 layers)"); None = automatic
    bars_text: BeamBarsTextOut


class WallPlanOut(BaseModel):
    """A wall or core on the plan (world mm): drawn on every storey in `storey_ids`."""

    id: str
    label_text: str  # "W1"
    size_text: str  # "200" (thickness, whole mm)
    note_text: str | None  # "(core)"
    storey_ids: list[str]  # every storey it spans, lowest first
    nodes: list[str]  # the polyline
    points: list[PointOut]
    outlines: list[list[PointOut]]  # one band per segment, as a beam outline
    thickness_mm: float
    is_core: bool
    label_point: PointOut
    text_angle_deg: float
    status: ElementStatus


class SlabEdgeOut(BaseModel):
    """One side of a slab's rectangular panel and its condition (spec 19 step 2)."""

    start: PointOut
    end: PointOut
    is_short: bool
    members: list[str]
    detected: Literal["continuous", "partly continuous", "discontinuous"]
    condition: Literal["continuous", "discontinuous"]  # what the design uses
    overridden: bool
    reason: str  # "slab S2 across", "no slab across; set continuous by the engineer"


class SlabPlanOut(BaseModel):
    """A slab on the plan, drawn as its panel (unit 3.7)."""

    id: str
    label_text: str  # "S1"
    size_text: str  # "150" (thickness, whole mm)
    type_text: str  # "two-way" / "one-way" / "irregular" / "cantilever"
    note_text: str | None  # "(cant.)": printed after the label and size (spec 10 step 3c)
    is_cantilever: bool
    storey_id: str
    boundary: list[str]
    slab_type: SlabType
    thickness_mm: float
    # None when its beams and walls no longer close exactly one panel (kept; spec 12 issue)
    polygon: list[PointOut] | None
    label_point: PointOut | None
    issue: str | None  # broken panel, or a type that no longer fits the panel's shape
    status: ElementStatus
    # rectangular panels only (None: cantilever, broken or irregular); Table 3.14 type
    edges: list[SlabEdgeOut] | None = None
    panel_case_text: str | None = None


class PanelOut(BaseModel):
    """A closed region of beams and walls on a storey, with or without a slab (unit 3.7)."""

    key: str  # "S1:2": storey id and the panel's place on the storey
    storey_id: str
    polygon: list[PointOut]  # anticlockwise, world mm
    members: list[str]  # beam / wall ids along the boundary
    shape: PanelShape
    suggested_type: SlabType
    type_text: str
    lx_text: str | None  # shorter side, project length unit (rectangular only)
    ly_text: str | None
    note: str | None  # irregular: "irregular panel: add a beam to split it ..."
    slab_id: str | None  # the slab placed in it, if any
    label_point: PointOut


class FoundationPlanOut(BaseModel):
    """A foundation on the plan (spec 10 step 4): a nominal footprint, its supports grown
    by a practice margin, until design sizes it (spec 22). Drawn on the lowest storey."""

    id: str
    label_text: str  # "F1"
    type_text: str  # "pad" / "strip" / "combined"
    note_text: str  # "not sized": printed after the label
    foundation_type: FoundationType
    supports: list[str]
    soil_ref: str
    soil_text: str  # the soil profile's name
    storey_id: str  # the lowest storey
    outlines: list[list[PointOut]]  # anticlockwise; one band per wall segment for a strip
    outline_roles: list[str]  # per outline: "footing"; a strap's "boundary pad", "interior pad",
    # "strap beam" (spec 22 step 2d)
    outline_tops_mm: list[float]  # 3D top of each outline (a strap beam at its own depth)
    label_point: PointOut
    text_angle_deg: float  # kept readable, (-90, 90]
    status: ElementStatus
    # 3D view (spec 13 step 1), display only: underside at the founding depth, top a
    # nominal thickness above; depth_assumed: no founding depth entered (drawn ghosted)
    bottom_mm: float
    top_mm: float
    depth_assumed: bool


class SoilOut(BaseModel):
    """A soil profile for the Soils page (spec 10 step 4). Depths are below the base level
    of the lowest storey, in the project length unit; levels in m."""

    id: str
    name: str
    bearing_capacity_kPa: float
    unit_weight_kN_per_m3: float
    founding_depth: float | None
    groundwater_depth: float | None
    bearing_text: str  # "150.0 kPa"
    unit_weight_text: str  # "19.0 kN/m³"
    founding_depth_text: str | None  # "1200" (mm) / "1.200" (m)
    founding_level_text: str | None  # "-1.200" printed with a true minus (U+2212)
    groundwater_depth_text: str | None
    groundwater_level_text: str | None
    allowable_basis: AllowableBasis
    used_by: list[str]  # foundation ids linked to it


class ModelView(BaseModel):
    """The model as the editor shows it: grids and storeys in the length unit (levels in m),
    lowest storey first, the explorer tree and snap points. Element data joins it in
    spec 10 (renamed from GridsStoreysView, step 1a)."""

    length_unit: LengthUnit
    length_unit_label: str  # field suffix and table header unit: "mm" or "m"
    bay_entry_example: str  # "5 × 6000" (mm) / "5 × 6.0" (m)
    base_level_m: float
    base_level_text: str
    grids: list[GridOut]
    storeys: list[StoreyOut]
    plan_extent: ExtentOut | None  # visible grids only; None without visible lines
    foundation_count: int  # project-wide (model tree section "Foundations")
    intersections: list[IntersectionOut]  # visible grids only (snapping)
    tree: TreeNodeOut  # the model explorer (unit 3.5d)
    tree_expanded: list[str]  # expanded node keys that exist (saved, or the default)
    columns: list[ColumnPlanOut]  # spec 10 step 2a
    beams: list[BeamPlanOut]
    walls: list[WallPlanOut]  # spec 10 step 3
    slabs: list[SlabPlanOut]
    panels: list[PanelOut]  # every storey
    foundations: list[FoundationPlanOut]  # spec 10 step 4
    soils: list[SoilOut]
    underlays: list[UnderlayOut]  # spec 11 step 2
    cursor: CursorFormat


class ModelResponse(ProjectResponse):
    view: ModelView
