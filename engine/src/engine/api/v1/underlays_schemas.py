"""Underlay requests and the underlay part of the model view (spec 11 step 2).

Points are world or drawing-frame millimetres, as the engine sent them (the canvas never
converts units). The display geometry itself travels separately (`UnderlayGeometryOut`).
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    """A parsed DXF ready to import; `needs_units` when the file does not say its units."""

    needs_units: bool
    inspection_id: str | None = None
    file_name: str
    source_path: str
    sha256: str | None = None
    units: DrawingUnits | None = None
    units_from_file: bool = False
    layers: list[LayerOut] = []
    extent: ExtentOut | None = None  # drawing frame, mm
    entity_count: int = 0
    skipped: list[SkippedOut] = []
    warnings: list[str] = []
    geometry_bytes: int = 0  # compressed size stored in the project file
    geometry_text: str = ""  # "5.2 MB"


class InspectJobOut(BaseModel):
    """A background DXF inspection (spec 11 step 2a-2); poll until it is no longer running."""

    job_id: str
    file_name: str
    source_path: str
    state: Literal["running", "done", "failed", "cancelled"]
    phase: Literal["starting", "reading", "processing"] | None  # while running
    entities_processed: int
    inspection: InspectionOut | None = None  # done (needs_units when the file has no units)
    error: str | None = None  # failed: the reason


class PointIn(_Strict):
    x_mm: float = Field(allow_inf_nan=False)
    y_mm: float = Field(allow_inf_nan=False)


class NodeIn(_Strict):
    node: Annotated[str, Field(min_length=1, max_length=64)]


class ImportUnderlayRequest(_Strict):
    inspection_id: Annotated[str, Field(min_length=1, max_length=64)]
    storey_ids: Annotated[list[str], Field(min_length=1)]
    base_point: PointIn  # drawing frame, mm
    target: PointIn | NodeIn  # world mm (a grid intersection from the view) or a node
    rotation_deg: float = Field(default=0.0, allow_inf_nan=False)
    hidden_layers: list[LayerName] | None = None  # None: layers off or frozen in the file
    replace: bool = False  # replace an underlay already on a chosen storey


class EditUnderlayRequest(_Strict):
    base_point: PointIn | None = None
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

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.hidden_layers is None and self.opacity_percent is None:
            raise ValueError("give hidden_layers or opacity_percent")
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
    transform: TransformOut
    extent: ExtentOut | None  # world mm


class UnderlayGeometryOut(BaseModel):
    """Display geometry in stored units (multiples of `scale_mm`, drawing frame); the
    underlay's `transform` maps it to world mm. Polylines: [layer index, closed 0|1, x0, y0,
    x1, y1, ...]; texts: [layer index, x, y, height, rotation in degrees, text]."""

    format: Literal[1]
    scale_mm: float
    layers: list[str]
    polylines: list[list[int]]
    texts: list[list[int | float | str]]
