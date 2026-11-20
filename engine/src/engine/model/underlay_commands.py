"""Underlay edits (spec 11 step 2): pure, project in → changed project out.

Placement edits (base point, target, rotation) are model edits and undoable; hidden layers
and opacity are view settings (founder). The API runs the full model check afterwards.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from engine.model.commands import (
    Applied,
    CommandError,
    Location,
    PlanPoint,
    UnknownIdError,
    next_id,
    node_at,
    without_unused_nodes,
)
from engine.model.project import Project
from engine.model.underlays import (
    UNDERLAY_PREFIX,
    DEFAULT_OPACITY_percent,
    UnderlayDrawing,
    UnderlayPlacement,
    UnderlayView,
    default_view,
)


@dataclass(frozen=True)
class Transform:
    """Affine map of stored drawing coordinates to world mm (Konva order):
    x' = a x + c y + e, y' = b x + d y + f."""

    a: float
    b: float
    c: float
    d: float
    e: float
    f: float

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f


def underlay_transform(
    project: Project, placement: UnderlayPlacement, scale_mm: float
) -> Transform:
    """world = target + R(rotation) · (scale · q - base), q in stored units of `scale_mm`."""
    node = next(n for n in project.nodes if n.id == placement.target_node)
    angle = math.radians(placement.rotation_deg)
    cos, sin = math.cos(angle), math.sin(angle)
    bx, by = placement.base_x_mm, placement.base_y_mm
    return Transform(
        a=scale_mm * cos,
        b=scale_mm * sin,
        c=-scale_mm * sin,
        d=scale_mm * cos,
        e=node.x_mm - (cos * bx - sin * by),
        f=node.y_mm - (sin * bx + cos * by),
    )


def storey_name(project: Project, storey_id: str) -> str:
    return next((s.name for s in project.storeys if s.id == storey_id), storey_id)


def placement(project: Project, underlay_id: str) -> UnderlayPlacement:
    for u in project.underlays:
        if u.id == underlay_id:
            return u
    raise UnknownIdError(f"no underlay {underlay_id}")


def drawing_of(project: Project, placement: UnderlayPlacement) -> UnderlayDrawing:
    return next(d for d in project.underlay_drawings if d.id == placement.drawing_id)


def effective_view(project: Project, placement: UnderlayPlacement) -> UnderlayView:
    """The saved view of the underlay, or the default one."""
    for v in project.view.underlays:
        if v.placement_id == placement.id:
            return v
    return default_view(placement.id, drawing_of(project, placement))


# Hidden layers and opacity by (storey id, drawing id), remembered for the session.
ViewMemory = dict[tuple[str, str], tuple[tuple[str, ...], int]]


def remembered_views(project: Project) -> ViewMemory:
    """The saved views of the project's underlays, keyed by storey + drawing."""
    placements = {u.id: u for u in project.underlays}
    return {
        (placements[v.placement_id].storey_id, placements[v.placement_id].drawing_id): (
            v.hidden_layers,
            v.opacity_percent,
        )
        for v in project.view.underlays
    }


def with_remembered_views(project: Project, memory: ViewMemory) -> Project:
    """Underlays without a view (back after undo or redo) get their remembered view."""
    have = {v.placement_id for v in project.view.underlays}
    added: list[UnderlayView] = []
    for u in project.underlays:
        remembered = memory.get((u.storey_id, u.drawing_id))
        if u.id in have or remembered is None:
            continue
        hidden, opacity = remembered
        added.append(UnderlayView(placement_id=u.id, hidden_layers=hidden, opacity_percent=opacity))
    if not added:
        return project
    views = (*project.view.underlays, *added)
    return project.model_copy(update={"view": project.view.model_copy(update={"underlays": views})})


def add_underlays(
    project: Project,
    drawing: UnderlayDrawing,
    storey_ids: Sequence[str],
    base: PlanPoint,
    target: Location,
    rotation_deg: float,
    hidden_layers: Sequence[str],
    *,
    replace: bool = False,
    opacity_percent: int = DEFAULT_OPACITY_percent,
) -> Applied:
    """One drawing, one placement per storey. The caller picks the drawing id (the session
    never reuses one, so undo always finds the right geometry). Hidden layers and opacity
    start each placement's view (a view setting)."""
    if not storey_ids:
        raise CommandError("choose at least one storey for the underlay")
    if len(set(storey_ids)) != len(storey_ids):
        raise CommandError("a storey is listed more than once")
    known = {s.id for s in project.storeys}
    for storey_id in storey_ids:
        if storey_id not in known:
            raise UnknownIdError(f"no storey {storey_id}")
    taken = [u for u in project.underlays if u.storey_id in storey_ids]
    if taken and not replace:
        first = taken[0]
        raise CommandError(
            f"{storey_name(project, first.storey_id)} already has an underlay"
            f" ({drawing_of(project, first).file_name}); replace it to import another"
        )
    for old in taken:
        project = _without(project, old.id)
    if drawing.id in {d.id for d in project.underlay_drawings}:
        raise CommandError(f"underlay drawing {drawing.id} already exists")
    project, node_id = node_at(project, target)
    drawing_id = drawing.id
    placements: list[UnderlayPlacement] = []
    views: list[UnderlayView] = []
    used = [u.id for u in project.underlays]
    for storey_id in storey_ids:
        underlay_id = next_id(UNDERLAY_PREFIX, used)
        used.append(underlay_id)
        placements.append(
            UnderlayPlacement(
                id=underlay_id,
                storey_id=storey_id,
                drawing_id=drawing_id,
                base_x_mm=base.x_mm,
                base_y_mm=base.y_mm,
                target_node=node_id,
                rotation_deg=_rotation(rotation_deg),
            )
        )
        views.append(
            UnderlayView(
                placement_id=underlay_id,
                hidden_layers=tuple(hidden_layers),
                opacity_percent=opacity_percent,
            )
        )
    changed = project.model_copy(
        update={
            "underlay_drawings": (*project.underlay_drawings, drawing),
            "underlays": (*project.underlays, *placements),
            "view": project.view.model_copy(
                update={"underlays": (*project.view.underlays, *views)}
            ),
        }
    )
    names = ", ".join(storey_name(project, s) for s in storey_ids)
    return Applied(
        changed,
        f"Import underlay {drawing.file_name} to {names}",
        (drawing_id, *(p.id for p in placements)),
    )


def edit_underlay(
    project: Project,
    underlay_id: str,
    base: PlanPoint | None = None,
    target: Location | None = None,
    rotation_deg: float | None = None,
) -> Applied:
    """Move the base point, the target or the rotation (undoable)."""
    old = placement(project, underlay_id)
    update: dict[str, object] = {}
    if base is not None:
        update |= {"base_x_mm": base.x_mm, "base_y_mm": base.y_mm}
    if target is not None:
        project, node_id = node_at(project, target)
        update["target_node"] = node_id
    if rotation_deg is not None:
        update["rotation_deg"] = _rotation(rotation_deg)
    if not update:
        raise CommandError("give at least one of base_point, target, rotation_deg")
    changed = _replaced(project, old.model_copy(update=update))
    label = f"Edit underlay {underlay_id} ({storey_name(project, old.storey_id)})"
    return Applied(without_unused_nodes(changed), label)


def set_underlay_view(
    project: Project,
    underlay_id: str,
    hidden_layers: Sequence[str] | None = None,
    opacity_percent: int | None = None,
) -> Project:
    """Hidden layers and opacity: a view setting, never recorded in undo (founder)."""
    old = placement(project, underlay_id)
    view = effective_view(project, old)
    update: dict[str, object] = {}
    if hidden_layers is not None:
        update["hidden_layers"] = tuple(hidden_layers)
    if opacity_percent is not None:
        update["opacity_percent"] = opacity_percent
    if not update:
        raise CommandError("give hidden_layers or opacity_percent")
    view = view.model_copy(update=update)
    others = tuple(v for v in project.view.underlays if v.placement_id != underlay_id)
    return project.model_copy(
        update={"view": project.view.model_copy(update={"underlays": (*others, view)})}
    )


def remove_underlay(project: Project, underlay_id: str) -> Applied:
    old = placement(project, underlay_id)
    label = f"Remove underlay {underlay_id} ({storey_name(project, old.storey_id)})"
    return Applied(_without(project, underlay_id), label)


def without_underlays_on(project: Project, storey_id: str) -> Project:
    """The project without the underlay of `storey_id` (a deleted storey takes its own)."""
    for u in project.underlays:
        if u.storey_id == storey_id:
            return _without(project, u.id)
    return project


def _without(project: Project, underlay_id: str) -> Project:
    """Drop the placement, its view, an unused drawing and an unused target node."""
    underlays = tuple(u for u in project.underlays if u.id != underlay_id)
    used = {u.drawing_id for u in underlays}
    views = tuple(v for v in project.view.underlays if v.placement_id != underlay_id)
    changed = project.model_copy(
        update={
            "underlays": underlays,
            "underlay_drawings": tuple(d for d in project.underlay_drawings if d.id in used),
            "view": project.view.model_copy(update={"underlays": views}),
        }
    )
    return without_unused_nodes(changed)


def _replaced(project: Project, changed: UnderlayPlacement) -> Project:
    underlays = tuple(changed if u.id == changed.id else u for u in project.underlays)
    return project.model_copy(update={"underlays": underlays})


def _rotation(rotation_deg: float) -> float:
    """Normalised to (-180°, 180°]."""
    if not math.isfinite(rotation_deg):
        raise CommandError("rotation must be a finite number of degrees")
    turned = math.fmod(rotation_deg, 360.0)
    if turned <= -180.0:
        turned += 360.0
    elif turned > 180.0:
        turned -= 360.0
    return turned
