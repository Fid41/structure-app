"""Underlay requests and the underlay part of the model view (spec 11 step 2).

Points are world or drawing-frame millimetres, as the engine sent them (the canvas never
converts units). The display geometry itself travels separately (`UnderlayGeometryOut`).
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from engine.model.underlays import DrawingUnits, LayerName, Opacity

from .plan_schemas import ExtentOut, PointOut


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InspectRequest(_Strict):
    path: Annotated[str, Field(min_length=1, max_length=1024)]  # from the native Open dialog
    units: DrawingUnits | None = None  # None: from the file's $INSUNITS


class LayerOut(BaseModel):
    name: str
    entity_count: int
    visible_in_file: bool  # false when off or frozen in the DXF


class SkippedOut(BaseModel):
    entity_type: str
    count: int


class InspectionOut(BaseModel):
    """A parsed DXF ready to import."""

    inspection_id: str
    file_name: str
    source_path: str
    sha256: str
    units: DrawingUnits
    units_from_file: bool
    units_warning: str | None  # shown beside the units choice ("Drawing is 12 mm wide ...")
    layers: list[LayerOut]
    extent: ExtentOut | None  # drawing frame, mm
    entity_count: int
    skipped: list[SkippedOut]
    warnings: list[str]  # damaged file, large drawing, size and memory warnings
    geometry_bytes: int  # compressed size stored in the project file
    geometry_text: str  # "5.2 MB"
    memory_text: str | None  # peak memory of the drawing reader, "0.4 GB"
    # Stored geometry units -> drawing-frame mm, for the preview (spec 11 step 2b).
    preview_transform: "TransformOut"


class InspectJobOut(BaseModel):
    """A background DXF inspection (spec 11 step 2a-2); poll until it is no longer running."""

    job_id: str
    file_name: str
    source_path: str
    # needs_units: the file does not say its units; send them (no second read).
    # expired: waited for units too long; inspect again.
    state: Literal["running", "needs_units", "done", "failed", "cancelled", "expired"]
    phase: Literal["starting", "reading", "processing"] | None  # while running
    entities_processed: int
    inspection: InspectionOut | None = None  # done
    error: str | None = None  # failed / expired: the reason
    can_change_units: bool  # the drawing is still held: units can be chosen or changed


class InspectUnitsRequest(_Strict):
    units: DrawingUnits


class PointIn(_Strict):
    x_mm: float = Field(allow_inf_nan=False)
    y_mm: float = Field(allow_inf_nan=False)


class GeometryPointIn(_Strict):
    """A point in stored geometry units (a snapped vertex as the geometry gives it); the
    engine converts it to drawing-frame mm (spec 11 step 2b)."""

    geometry_x: float = Field(allow_inf_nan=False)
    geometry_y: float = Field(allow_inf_nan=False)


class NodeIn(_Strict):
    node: Annotated[str, Field(min_length=1, max_length=64)]


class ImportUnderlayRequest(_Strict):
    inspection_id: Annotated[str, Field(min_length=1, max_length=64)]
    storey_ids: Annotated[list[str], Field(min_length=1)]
    base_point: PointIn | GeometryPointIn  # drawing frame mm, or a geometry vertex
    target: PointIn | NodeIn  # world mm (a grid intersection from the view) or a node
    rotation_deg: float = Field(default=0.0, allow_inf_nan=False)
    hidden_layers: list[LayerName] | None = None  # None: layers off or frozen in the file
    opacity_percent: Opacity | None = None  # None: the default (40 %); a view setting
    replace: bool = False  # replace an underlay already on a chosen storey


class EditUnderlayRequest(_Strict):
    base_point: PointIn | GeometryPointIn | None = None
    target: PointIn | NodeIn | None = None
    rotation_deg: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.base_point is None and self.target is None and self.rotation_deg is None:
            raise ValueError("give at least one of base_point, target, rotation_deg")
        return self


class UnderlayViewRequest(_Strict):
    hidden_layers: list[LayerName] | None = None
    opacity_percent: Opacity | None = None
    visible: StrictBool | None = None  # shown on the plan (true or false only)

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.hidden_layers is None and self.opacity_percent is None and self.visible is None:
            raise ValueError("give hidden_layers, opacity_percent or visible")
        return self


class TransformOut(BaseModel):
    """Stored geometry coordinates → world mm: x' = a x + c y + e, y' = b x + d y + f."""

    a: float
    b: float
    c: float
    d: float
    e: float
    f: float


class UnderlayLayerOut(LayerOut):
    shown: bool  # view setting


class UnderlayOut(BaseModel):
    id: str
    storey_id: str
    storey_name: str
    drawing_id: str
    file_name: str
    source_path: str
    sha256: str
    units: DrawingUnits
    entity_count: int
    base_point: PointOut  # drawing frame, mm
    target_node: str
    target_point: PointOut  # world mm
    target_label: str | None  # grid intersection label ("A/1"), None off any intersection
    rotation_deg: float
    rotation_text: str  # "30.000°"
    layers: list[UnderlayLayerOut]
    opacity_percent: int
    opacity_text: str  # "40 %"
    visible: bool  # shown on the plan (view setting)
    transform: TransformOut
    extent: ExtentOut | None  # world mm


class UnderlayGeometryOut(BaseModel):
    """Display geometry in stored units (multiples of `scale_mm`, drawing frame); the
    underlay's `transform` maps it to world mm. Polylines: [layer index, closed 0|1, x0, y0,
    x1, y1, ...]; texts: [layer index, x, y, height, rotation in degrees, text]; centres
    (snap centres of closed shapes under 1200 mm across, step 3b): [layer index, cx, cy, min
    x, min y, max x, max y]; missing in drawings imported before step 3b."""

    format: Literal[1]
    scale_mm: float
    layers: list[str]
    polylines: list[list[int]]
    texts: list[list[int | float | str]]
    centres: list[list[int]] = []


InspectionOut.model_rebuild()
