"""The engineer's drawing edits applied on top of a generated drawing (spec 26 step 2, 6.4b).

The base drawing is cached; edits are applied to it on every request (cheap: only the moved
items are checked). A moved label keeps its leader on the bar; a moved item that clashes is
flagged and listed in the warnings, never refused. A move whose item is no longer in the
drawing (a re-design removed it) is reported once. A drawing split off an edited group, with no
edits of its own, takes the group's moves whose items it still has.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from engine.drawings.scales import NO_SCALES
from engine.drawings.scene import (
    Dimension,
    Drawing,
    DrawingHead,
    Item,
    Leader,
    Text,
    View,
    boxes,
    overlaps,
    segment_hits_box,
    segments,
)
from engine.model.drawing_edits import DrawingEdit
from engine.model.project import Project


def leader_of(label_id: str) -> str:
    return label_id.replace("label:", "leader:", 1)


def is_label(item: Item) -> bool:
    """Bar labels are movable (grid labels, tags and levels are not)."""
    return isinstance(item, Text) and "label:" in item.id and not item.id.startswith("grid-")


def effective_edit(project: Project, head: DrawingHead) -> tuple[DrawingEdit | None, str | None]:
    """The drawing's own edit, else one inherited from the edited group it was split off
    (its id, for the message)."""
    own = next((e for e in project.drawing_edits if e.drawing_id == head.id), None)
    if own is not None:
        return own, None
    for edit in project.drawing_edits:
        if set(edit.members) & set(head.members):
            return edit.model_copy(update={"drawing_id": head.id, "notes": ()}), edit.drawing_id
    return None, None


def edited(
    drawing: Drawing,
    edit: DrawingEdit | None,
    inherited_from: str | None,
    defaults: Mapping[str, int] = NO_SCALES,
) -> Drawing:
    """`drawing` laid out at the edit's view scales, with the moves made at those scales
    applied (6.5a); `defaults` are the views' default scales (a move without a scale)."""
    if edit is None:
        return drawing
    found: set[str] = set()
    active: set[str] = set()  # moves made at the scale a view is shown at
    views: list[View] = []
    warnings = list(drawing.warnings)
    for view in drawing.views:
        at = defaults.get(view.id, view.scale)
        labels = {m.item_id: m for m in edit.labels if (m.scale or at) == view.scale}
        dims = {m.item_id: m for m in edit.dimensions if (m.scale or at) == view.scale}
        active |= set(labels) | set(dims)
        moved_ids: set[str] = set()
        items: list[Item] = []
        for item in view.items:
            if is_label(item) and item.id in labels:
                assert isinstance(item, Text)
                m = labels[item.id]
                item = replace(item, at=(item.at[0] + m.dx_mm, item.at[1] + m.dy_mm), moved=True)
            elif isinstance(item, Dimension) and item.id in dims:
                d = dims[item.id]
                item = replace(
                    item,
                    offset_mm=item.offset_mm + d.offset_mm,
                    along_mm=item.along_mm + d.along_mm,
                    moved=True,
                )
            elif isinstance(item, Leader) and item.id in {leader_of(i) for i in labels}:
                m = next(labels[i] for i in labels if leader_of(i) == item.id)
                tail = [(x + m.dx_mm, y + m.dy_mm) for x, y in item.points[:-1]]
                item = replace(item, points=(*tail, item.points[-1]))
            if getattr(item, "moved", False):
                moved_ids.add(item.id)
            items.append(item)
        found |= moved_ids
        flagged = _clashing(items, moved_ids)
        for item_id in sorted(flagged):
            warnings.append(f"{_name(items, item_id)}: moved where it clashes (highlighted)")
        views.append(replace(view, items=tuple(_flag(i, flagged) for i in items)))
    if not inherited_from:
        for item_id in sorted(active - found):
            warnings.append(f"A moved item ({item_id}) is no longer on this drawing")
    else:
        warnings.append(f"Label and dimension moves taken from {inherited_from} (group split)")
    return replace(drawing, views=tuple(views), warnings=tuple(warnings))


def _clashing(items: Sequence[Item], moved_ids: set[str]) -> set[str]:
    """Moved items whose text overlaps another mark or is crossed by another line (not its
    own leader or dimension line)."""
    flagged: set[str] = set()
    for item in items:
        if item.id not in moved_ids:
            continue
        own = {item.id, leader_of(item.id)}
        others = [o for o in items if o.id not in own]
        if any(overlaps(box, b) for box in boxes(item) for o in others for b in boxes(o)) or any(
            segment_hits_box(s, box) for box in boxes(item) for o in others for s in segments(o)
        ):
            flagged.add(item.id)
    return flagged


def _flag(item: Item, flagged: set[str]) -> Item:
    return replace(item, clash=True) if item.id in flagged else item  # type: ignore[arg-type]


def _name(items: Sequence[Item], item_id: str) -> str:
    item = next(i for i in items if i.id == item_id)
    return item.text if isinstance(item, Text | Dimension) else item_id
