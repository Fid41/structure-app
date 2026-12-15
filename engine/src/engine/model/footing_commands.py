"""Turning pads into a combined or strap footing (spec 22 step 2d, founder): each one undoable
command, offered by the model check's foundation warnings.

- `combine_pads`: two pads on the same soil become one combined footing under both columns.
- `use_strap`: the pad of a column at a site boundary, and the pad of its interior partner if
  it has one, become one strap footing. The partner is the nearest column at the lowest
  storey within `STRAP_ANGLE_TOLERANCE_deg` of the boundary's inward normal whose foundation
  is a pad or none; a partner already on a combined or strap footing is refused.

Each refusal reason is also what the model check shows beside a disabled action.
"""

import math

from engine.model.commands import Applied, CommandError, add_foundation, delete_elements
from engine.model.elements import Column, Foundation
from engine.model.project import Project, STRAP_ANGLE_TOLERANCE_deg, boundary_normal, revalidated


def _foundations_of(project: Project) -> dict[str, Foundation]:
    return {s: e for e in project.elements if isinstance(e, Foundation) for s in e.supports}


def combine_refusal(project: Project, foundation_ids: tuple[str, ...]) -> str | None:
    """Why the foundations cannot become one combined footing, or None."""
    by_id = {e.id: e for e in project.elements}
    if len(foundation_ids) != 2 or len(set(foundation_ids)) != 2:
        return "a combined footing takes two pads"
    found = [by_id.get(i) for i in foundation_ids]
    for i, f in zip(foundation_ids, found, strict=True):
        if not isinstance(f, Foundation):
            return f"{i} is not a foundation"
        if f.foundation_type != "pad":
            return f"{i} is a {f.foundation_type} footing: only pads can be combined"
    a, b = found
    assert isinstance(a, Foundation) and isinstance(b, Foundation)
    if a.soil_ref != b.soil_ref:
        return (
            f"{a.id} and {b.id} sit on different soils ({a.soil_ref}, {b.soil_ref}): "
            "give them the same soil first"
        )
    return None


def combine_pads(project: Project, foundation_ids: tuple[str, ...]) -> Applied:
    if reason := combine_refusal(project, foundation_ids):
        raise CommandError(reason)
    by_id = {e.id: e for e in project.elements}
    pads = [by_id[i] for i in foundation_ids]
    assert all(isinstance(p, Foundation) for p in pads)
    columns = [p.supports[0] for p in pads if isinstance(p, Foundation)]
    soil = pads[0].soil_ref if isinstance(pads[0], Foundation) else ""
    removed = delete_elements(project, foundation_ids).project
    added = add_foundation(revalidated(removed), "combined", columns, soil)
    label = f"Use a combined footing for {' + '.join(foundation_ids)}"
    return Applied(added.project, label, added.created)


def strap_partner(project: Project, column: Column) -> tuple[Column | None, str | None]:
    """(interior partner, None), or (None, why not)."""
    if column.boundary_side is None:
        return None, f"{column.id} is not at a site boundary"
    lowest = project.storeys[0].id if project.storeys else None
    nodes = {n.id: n for n in project.nodes}
    a = nodes[column.node]
    inward = boundary_normal(project, column)
    best: tuple[float, Column] | None = None
    for c in project.elements:
        if not isinstance(c, Column) or c.id == column.id:
            continue
        if lowest not in (c.storey_from, c.storey_to):
            continue
        b = nodes[c.node]
        dx, dy = b.x_mm - a.x_mm, b.y_mm - a.y_mm
        distance = math.hypot(dx, dy)
        if distance == 0:
            continue
        cosine = (dx * inward[0] + dy * inward[1]) / distance
        if cosine < math.cos(math.radians(STRAP_ANGLE_TOLERANCE_deg)):
            continue
        if best is None or distance < best[0]:
            best = (distance, c)
    if best is None:
        return None, (
            f"no column inside {column.id}'s boundary within {STRAP_ANGLE_TOLERANCE_deg:g}° "
            "of its normal"
        )
    partner = best[1]
    on = _foundations_of(project).get(partner.id)
    if on is not None and on.foundation_type != "pad":
        return None, (
            f"{partner.id} already sits on {on.foundation_type} footing {on.id}: "
            "a strap needs its pad"
        )
    return partner, None


def strap_refusal(project: Project, foundation_id: str) -> str | None:
    f = next((e for e in project.elements if e.id == foundation_id), None)
    if not isinstance(f, Foundation) or f.foundation_type != "pad":
        return f"{foundation_id} is not a pad"
    column = next(e for e in project.elements if e.id == f.supports[0])
    assert isinstance(column, Column)
    return strap_partner(project, column)[1]


def use_strap(project: Project, foundation_id: str) -> Applied:
    if reason := strap_refusal(project, foundation_id):
        raise CommandError(reason)
    f = next(e for e in project.elements if e.id == foundation_id)
    assert isinstance(f, Foundation)
    column = next(e for e in project.elements if e.id == f.supports[0])
    assert isinstance(column, Column)
    partner, _ = strap_partner(project, column)
    assert partner is not None
    partner_pad = _foundations_of(project).get(partner.id)
    gone = (foundation_id, *([partner_pad.id] if partner_pad else []))
    removed = delete_elements(project, gone).project
    added = add_foundation(revalidated(removed), "strap", [column.id, partner.id], f.soil_ref)
    label = f"Use a strap footing for {column.id} + {partner.id}"
    return Applied(added.project, label, added.created)
