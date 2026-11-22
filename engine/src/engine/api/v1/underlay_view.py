"""The underlay part of the model view (spec 11 step 2): small display data only."""

import math

from engine.calc_trace.display import format_fixed
from engine.io.underlay_blob import GEOMETRY_SCALE_mm
from engine.model.grid_intersections import grid_intersections
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project
from engine.model.underlay_commands import (
    Transform,
    drawing_of,
    effective_view,
    storey_name,
    underlay_transform,
)
from engine.model.underlays import UnderlayDrawing, UnderlayPlacement, opacity_text

from .plan_schemas import ExtentOut, PointOut
from .underlays_schemas import TransformOut, UnderlayLayerOut, UnderlayOut

ROTATION_DECIMALS_deg = 3
VIEW_DECIMALS_mm = 3  # 1 µm, as the rest of the view


def underlays_out(project: Project) -> list[UnderlayOut]:
    intersections = grid_intersections(list(project.grids))
    nodes = {n.id: n for n in project.nodes}
    out: list[UnderlayOut] = []
    for placement in project.underlays:
        drawing = drawing_of(project, placement)
        view = effective_view(project, placement)
        node = nodes[placement.target_node]
        label = next(
            (
                i.label
                for i in intersections
                if math.hypot(i.point.x_mm - node.x_mm, i.point.y_mm - node.y_mm)
                <= NODE_MERGE_TOLERANCE_mm
            ),
            None,
        )
        transform = underlay_transform(project, placement, GEOMETRY_SCALE_mm)
        hidden = set(view.hidden_layers)
        out.append(
            UnderlayOut(
                id=placement.id,
                storey_id=placement.storey_id,
                storey_name=storey_name(project, placement.storey_id),
                drawing_id=drawing.id,
                file_name=drawing.file_name,
                source_path=drawing.source_path,
                sha256=drawing.sha256,
                units=drawing.units,
                entity_count=drawing.entity_count,
                base_point=_point(placement.base_x_mm, placement.base_y_mm),
                target_node=node.id,
                target_point=_point(node.x_mm, node.y_mm),
                target_label=label,
                rotation_deg=placement.rotation_deg,
                rotation_text=f"{format_fixed(placement.rotation_deg, ROTATION_DECIMALS_deg)}°",
                layers=[
                    UnderlayLayerOut(
                        name=layer.name,
                        entity_count=layer.entity_count,
                        visible_in_file=layer.visible_in_file,
                        shown=layer.name not in hidden,
                    )
                    for layer in drawing.layers
                ],
                opacity_percent=view.opacity_percent,
                opacity_text=opacity_text(view.opacity_percent),
                visible=view.visible,
                transform=TransformOut(**vars(transform)),
                extent=_world_extent(project, placement, drawing),
            )
        )
    return out


def _world_extent(
    project: Project, placement: UnderlayPlacement, drawing: UnderlayDrawing
) -> ExtentOut | None:
    """Bounding box of the turned drawing extent in world mm."""
    if drawing.extent is None:
        return None
    to_world: Transform = underlay_transform(project, placement, 1.0)
    e = drawing.extent
    corners = [
        to_world.apply(x, y) for x in (e.min_x_mm, e.max_x_mm) for y in (e.min_y_mm, e.max_y_mm)
    ]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    return ExtentOut(
        min_x_mm=_r(min(xs)), min_y_mm=_r(min(ys)), max_x_mm=_r(max(xs)), max_y_mm=_r(max(ys))
    )


def _point(x_mm: float, y_mm: float) -> PointOut:
    return PointOut(x_mm=_r(x_mm), y_mm=_r(y_mm))


def _r(value_mm: float) -> float:
    return round(value_mm, VIEW_DECIMALS_mm) + 0.0  # + 0.0: no negative zero
