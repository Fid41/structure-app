"""Copy a storey's layout to other storeys (spec 10 step 5, founder): pure, project in →
project and report out.

- Copied: the columns and walls on the source storey, its beams and its slabs (cantilever
  slabs included), with every size and property. Columns and walls arrive on each target
  as single-storey elements. Never copied: foundations, loads, results, overrides and
  drawing edits.
- Copies use the source's nodes, so columns stack exactly and copies follow grid edits
  like the originals (a cantilever tip node is shared too).
- Never a duplicate: an element already in the same place on a target is skipped and
  reported ("already there"); a beam or wall partly over another with different nodes is
  skipped as "overlaps B4". A slab is copied only onto a closed panel of the copied (or
  matching existing) beams and walls; a cantilever slab only with a back slab across its
  beam on the target; a cantilever beam only where it is held (as placement).
- Order per target (lowest first): columns, walls, beams, slabs, cantilever slabs, so each
  check sees what came before. The rules are checked here directly; the caller runs the
  full model check once on the result (a failure refuses the whole command).
"""

import itertools
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from engine.model.cantilever_slabs import problems
from engine.model.commands import (
    BEAM_PREFIX,
    COLUMN_PREFIX,
    SLAB_PREFIX,
    WALL_PREFIX,
    CommandError,
    UnknownIdError,
    next_id,
)
from engine.model.elements import Beam, Column, Element, Slab, Wall
from engine.model.geometry import Node
from engine.model.panels import detect_panels, matching
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project, collinear_overlap_mm
from engine.validation.cantilevers import is_cantilever, is_held

ALREADY_THERE = "already there"
OVERLAPS = "overlaps"
NO_PANEL = "no closed panel"
NO_BACK_SLAB = "no back slab"
NOT_HELD = "no back span or support"


@dataclass(frozen=True)
class Copied:
    id: str  # the new element
    source_id: str
    storey_id: str


@dataclass(frozen=True)
class Skipped:
    source_id: str
    storey_id: str
    reason: str  # one of the categories above (summary)
    detail: str  # "overlaps B9", "no back slab across B12"


@dataclass(frozen=True)
class CopyReport:
    copied: tuple[Copied, ...]
    skipped: tuple[Skipped, ...]

    @property
    def summary_text(self) -> str:
        """ "12 copied, 3 skipped: already there" / "…, 4 skipped: 3 already there, 1 no
        back slab"."""
        text = f"{len(self.copied)} copied"
        if not self.skipped:
            return text
        counts = Counter(s.reason for s in self.skipped)
        if len(counts) == 1:
            return f"{text}, {len(self.skipped)} skipped: {next(iter(counts))}"
        reasons = ", ".join(f"{n} {reason}" for reason, n in counts.items())
        return f"{text}, {len(self.skipped)} skipped: {reasons}"


@dataclass(frozen=True)
class CopyResult:
    project: Project
    label: str
    report: CopyReport


@dataclass
class _Target:
    """The copy onto one storey, built up element by element."""

    storey_id: str
    elements: list[Element]
    copied: list[Copied] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    # source beam / wall id → the id that stands for it on this storey (copy or existing)
    mapped: dict[str, str] = field(default_factory=dict)

    def skip(self, source_id: str, reason: str, detail: str | None = None) -> None:
        self.skipped.append(Skipped(source_id, self.storey_id, reason, detail or reason))


def copy_storey(project: Project, source: str, targets: Sequence[str]) -> CopyResult:
    order = [s.id for s in project.storeys]
    for storey_id in (source, *targets):
        if storey_id not in order:
            raise UnknownIdError(f"no storey {storey_id}")
    if not targets:
        raise CommandError("choose at least one storey to copy to")
    if source in targets:
        raise CommandError("a storey cannot be copied onto itself")
    if len(set(targets)) != len(targets):
        raise CommandError("each target storey may be listed once")
    names = {s.id: s.name for s in project.storeys}
    elements = list(project.elements)
    copied: list[Copied] = []
    skipped: list[Skipped] = []
    for storey_id in sorted(targets, key=order.index):
        target = _Target(storey_id, elements)
        _copy_onto(project, source, target, order)
        elements = target.elements
        copied += target.copied
        skipped += target.skipped
    changed = project.model_copy(update={"elements": tuple(elements)})
    report = CopyReport(tuple(copied), tuple(skipped))
    where = ", ".join(names[t] for t in sorted(targets, key=order.index))
    label = f"Copy {names[source]} to {where} ({len(copied)} elements)"
    return CopyResult(changed, label, report)


def _spans(element: Column | Wall, storey_id: str, order: list[str]) -> bool:
    low, high = sorted((order.index(element.storey_from), order.index(element.storey_to)))
    return low <= order.index(storey_id) <= high


def _with(project: Project, elements: list[Element]) -> Project:
    return project.model_copy(update={"elements": tuple(elements)})


def _new_id(prefix: str, elements: Sequence[Element]) -> str:
    return next_id(prefix, (e.id for e in elements))


def _copy_onto(project: Project, source: str, target: _Target, order: list[str]) -> None:
    nodes = {n.id: n for n in project.nodes}
    on_source = [e for e in project.elements if _on_storey(e, source, order)]
    for e in on_source:
        if isinstance(e, Column):
            _copy_column(e, target, order)
    for e in on_source:
        if isinstance(e, Wall):
            _copy_wall(e, target, order, nodes)
    for e in on_source:
        if isinstance(e, Beam):
            _copy_beam(e, target, nodes)
    _drop_unheld_cantilevers(project, on_source, target)
    for e in on_source:
        if isinstance(e, Slab) and e.cantilever is None:
            _copy_slab(project, e, target)
    for e in on_source:
        if isinstance(e, Slab) and e.cantilever is not None:
            _copy_cantilever_slab(project, e, target)


def _on_storey(e: Element, storey_id: str, order: list[str]) -> bool:
    if isinstance(e, Column | Wall):
        return _spans(e, storey_id, order)
    return isinstance(e, Beam | Slab) and e.storey_id == storey_id


def _copy_column(column: Column, target: _Target, order: list[str]) -> None:
    for other in target.elements:
        if (
            isinstance(other, Column)
            and other.node == column.node
            and _spans(other, target.storey_id, order)
        ):
            target.skip(column.id, ALREADY_THERE)
            return
    new_id = _new_id(COLUMN_PREFIX, target.elements)
    target.elements.append(
        column.model_copy(
            update={"id": new_id, "storey_from": target.storey_id, "storey_to": target.storey_id}
        )
    )
    target.copied.append(Copied(new_id, column.id, target.storey_id))


def _segments(polyline: Sequence[str]) -> list[tuple[str, str]]:
    return list(itertools.pairwise(polyline))


def _copy_wall(wall: Wall, target: _Target, order: list[str], nodes: dict[str, Node]) -> None:
    mine = _segments(wall.polyline)
    for other in target.elements:
        if not (isinstance(other, Wall) and _spans(other, target.storey_id, order)):
            continue
        theirs = _segments(other.polyline)
        if {frozenset(s) for s in theirs} == {frozenset(s) for s in mine}:
            target.mapped[wall.id] = other.id  # the same wall (or its twin) is there
            target.skip(wall.id, ALREADY_THERE)
            return
        if any(_overlap(m, t, nodes) for m in mine for t in theirs):
            target.skip(wall.id, OVERLAPS, f"overlaps {other.id}")
            return
    new_id = _new_id(WALL_PREFIX, target.elements)
    target.elements.append(
        wall.model_copy(
            update={"id": new_id, "storey_from": target.storey_id, "storey_to": target.storey_id}
        )
    )
    target.mapped[wall.id] = new_id
    target.copied.append(Copied(new_id, wall.id, target.storey_id))


def _overlap(first: tuple[str, str], second: tuple[str, str], nodes: dict[str, Node]) -> bool:
    return set(first) == set(second) or (
        collinear_overlap_mm(first, second, nodes) > NODE_MERGE_TOLERANCE_mm
    )


def _copy_beam(beam: Beam, target: _Target, nodes: dict[str, Node]) -> None:
    mine = (beam.start_node, beam.end_node)
    for other in target.elements:
        if not (isinstance(other, Beam) and other.storey_id == target.storey_id):
            continue
        theirs = (other.start_node, other.end_node)
        if set(theirs) == set(mine):
            target.mapped[beam.id] = other.id
            target.skip(beam.id, ALREADY_THERE)
            return
        if _overlap(mine, theirs, nodes):
            target.skip(beam.id, OVERLAPS, f"overlaps {other.id}")
            return
    new_id = _new_id(BEAM_PREFIX, target.elements)
    target.elements.append(beam.model_copy(update={"id": new_id, "storey_id": target.storey_id}))
    target.mapped[beam.id] = new_id
    target.copied.append(Copied(new_id, beam.id, target.storey_id))


def _drop_unheld_cantilevers(
    project: Project, on_source: Sequence[Element], target: _Target
) -> None:
    """A copied cantilever beam stays only where it is held on the target (as placement)."""
    copies = {c.id: c for c in target.copied}
    for e in on_source:
        if not (isinstance(e, Beam) and e.end_condition == "free"):
            continue
        new_id = target.mapped.get(e.id)
        if new_id not in copies:
            continue
        current = _with(project, target.elements)
        beam = next(b for b in target.elements if b.id == new_id)
        assert isinstance(beam, Beam)
        if is_cantilever(current, beam) and not is_held(current, beam):
            target.elements.remove(beam)
            target.copied.remove(copies[new_id])
            del target.mapped[e.id]
            target.skip(e.id, NOT_HELD)


def _copy_slab(project: Project, slab: Slab, target: _Target) -> None:
    mapped = tuple(target.mapped[m] for m in slab.boundary if m in target.mapped)
    current = _with(project, target.elements)
    found = (
        matching(detect_panels(current, target.storey_id), mapped)
        if len(mapped) == len(slab.boundary)
        else []
    )
    if len(found) != 1:
        target.skip(slab.id, NO_PANEL)
        return
    members = found[0].member_set
    for other in target.elements:
        if (
            isinstance(other, Slab)
            and other.cantilever is None
            and other.storey_id == target.storey_id
            and set(other.boundary) == members
        ):
            target.skip(slab.id, ALREADY_THERE)
            return
    new_id = _new_id(SLAB_PREFIX, target.elements)
    target.elements.append(
        slab.model_copy(update={"id": new_id, "storey_id": target.storey_id, "boundary": mapped})
    )
    target.copied.append(Copied(new_id, slab.id, target.storey_id))


def _copy_cantilever_slab(project: Project, slab: Slab, target: _Target) -> None:
    assert slab.cantilever is not None
    support = target.mapped.get(slab.boundary[0])
    if support is None:
        target.skip(slab.id, NO_BACK_SLAB, f"its beam {slab.boundary[0]} was not copied")
        return
    for other in target.elements:
        if (
            isinstance(other, Slab)
            and other.cantilever is not None
            and other.boundary == (support,)
            and other.cantilever.side == slab.cantilever.side
        ):
            target.skip(slab.id, ALREADY_THERE)
            return
    new_id = _new_id(SLAB_PREFIX, target.elements)
    copy = slab.model_copy(
        update={"id": new_id, "storey_id": target.storey_id, "boundary": (support,)}
    )
    candidate = _with(project, [*target.elements, copy])
    found = problems(candidate, copy, detect_panels(candidate, target.storey_id))
    if found:
        back = f"no back slab across {support}"
        reason = NO_BACK_SLAB if any("no back slab" in p for p in found) else OVERLAPS
        detail = back if reason == NO_BACK_SLAB else found[0].removeprefix(f"{new_id} ")
        target.skip(slab.id, reason, detail)
        return
    target.elements.append(copy)
    target.copied.append(Copied(new_id, slab.id, target.storey_id))
