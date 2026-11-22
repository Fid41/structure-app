"""DXF underlays: reference drawings to trace over (spec 11 step 2). Never structure.

- `UnderlayDrawing`: what was imported (file, SHA-256, units, layers). Its display geometry
  lives in the project file's `underlay_drawings` table beside it, outside the model, so undo
  snapshots and model checks never copy it. One drawing can serve several storeys.
- `UnderlayPlacement`: one per storey; the drawing's base point (drawing frame, mm) goes on
  the target node, turned by `rotation_deg`. Undoable. The target is a node, so it follows
  grid edits like columns do (founder: alignment to a grid intersection).
- `UnderlayView`: which layers are hidden, the opacity and whether it is shown. View
  settings (founder): saved with the project, not recorded in undo, never part of a design.
  Without an entry the layers off or frozen in the file are hidden, the opacity is 40 % and
  the underlay is shown.

Nothing in analysis, results or reports reads these (spec 11 §6).
"""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from engine.model.base import Finite, Frozen, Id

UNDERLAY_PREFIX = "U"
DRAWING_PREFIX = "D"
DEFAULT_OPACITY_percent = 40  # founder (spec 11 step 2)

LayerName = Annotated[str, StringConstraints(min_length=1, max_length=255)]
SourcePath = Annotated[str, StringConstraints(min_length=1, max_length=1024)]
FileName = Annotated[str, StringConstraints(min_length=1, max_length=255)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Rotation = Annotated[float, Field(gt=-180, le=180, allow_inf_nan=False)]
Opacity = Annotated[int, Field(ge=0, le=100)]
DrawingUnits = Literal["mm", "cm", "m"]


class UnderlayLayer(Frozen):
    name: LayerName
    entity_count: Annotated[int, Field(ge=0)]
    visible_in_file: bool


class UnderlayExtent(Frozen):
    """Bounding box of the drawing in its own frame (mm)."""

    min_x_mm: Finite
    min_y_mm: Finite
    max_x_mm: Finite
    max_y_mm: Finite


class UnderlayDrawing(Frozen):
    id: Id
    file_name: FileName
    source_path: SourcePath  # where it was imported from ("Reload from file" later)
    sha256: Sha256  # of the source file as imported
    units: DrawingUnits
    layers: tuple[UnderlayLayer, ...]
    entity_count: Annotated[int, Field(ge=0)]
    extent: UnderlayExtent | None


class UnderlayPlacement(Frozen):
    id: Id
    storey_id: Id
    drawing_id: Id
    base_x_mm: Finite  # base point in the drawing frame
    base_y_mm: Finite
    target_node: Id  # the base point lands here (world)
    rotation_deg: Rotation = 0.0  # anticlockwise about the base point


class UnderlayView(Frozen):
    placement_id: Id
    hidden_layers: tuple[LayerName, ...] = ()
    opacity_percent: Opacity = DEFAULT_OPACITY_percent
    visible: bool = True  # shown on the plan (U, explorer eye)


def opacity_text(opacity_percent: int) -> str:
    """Display text of an underlay opacity ("40 %")."""
    return f"{opacity_percent} %"


def default_view(placement_id: str, drawing: UnderlayDrawing) -> UnderlayView:
    """Layers off or frozen in the file start hidden (spec 11 step 1)."""
    hidden = tuple(layer.name for layer in drawing.layers if not layer.visible_in_file)
    return UnderlayView(placement_id=placement_id, hidden_layers=hidden)
