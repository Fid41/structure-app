"""Undo / redo history of one session (spec 10 step 1a).

Snapshot undo (founder, unit 3.6): every model edit is recorded as the whole project before
and after it. Frozen Pydantic copies share their unchanged parts, so a snapshot is cheap.
Every model edit goes through the history (grids, storeys, settings, and the element
commands of step 1b), so restoring a snapshot can never drop a later edit.

Undo and redo restore the MODEL only: `view` (display choices), `meta` and `results` stay as
they are now. Results of elements that no longer exist are dropped; hidden grids that no
longer exist are forgotten, and so are the views of underlays that no longer exist.
"""

from collections import deque
from dataclasses import dataclass

from engine.model.project import Project, revalidated

# Practice value (founder, unit 3.6): enough for a working session; the oldest drops off.
HISTORY_MAX_ENTRIES = 100

# Project fields that are not part of the model: kept as they are on undo and redo.
NOT_MODEL_FIELDS = frozenset({"meta", "results", "view"})
MODEL_FIELDS = tuple(f for f in Project.model_fields if f not in NOT_MODEL_FIELDS)


class HistoryError(Exception):
    """Nothing to undo or redo, or the history no longer matches the model."""


@dataclass(frozen=True)
class HistoryEntry:
    label: str  # "Add storey S1", shown as "Undo Add storey S1"
    before: Project
    after: Project


@dataclass(frozen=True)
class HistoryState:
    can_undo: bool = False
    can_redo: bool = False
    undo_label: str | None = None
    redo_label: str | None = None
    # Goes up with every model edit, undo, redo and history reset (spec 12 step 2): the UI
    # marks its validation report out of date when it changes. View-only edits leave it.
    model_revision: int = 0


def model_state(project: Project) -> tuple[object, ...]:
    """The model part of a project: what an edit changes and undo restores."""
    return tuple(getattr(project, f) for f in MODEL_FIELDS)


def model_changed(before: Project, after: Project) -> bool:
    return model_state(before) != model_state(after)


def restored(current: Project, snapshot: Project) -> Project:
    """`current` with the model of `snapshot`; view, meta and results kept."""
    update = {f: getattr(snapshot, f) for f in MODEL_FIELDS}
    element_ids = {e.id for e in snapshot.elements}
    grid_ids = {g.id for g in snapshot.grids}
    update["results"] = tuple(r for r in current.results if r.element_id in element_ids)
    hidden = tuple(h for h in current.view.hidden_grid_ids if h in grid_ids)
    # Underlay views are kept only for placements that are the same underlay (same storey
    # and drawing) before and after; ids can be reused (spec 11 step 2a-2).
    now = {u.id: (u.storey_id, u.drawing_id) for u in current.underlays}
    then = {u.id: (u.storey_id, u.drawing_id) for u in snapshot.underlays}
    views = tuple(
        v
        for v in current.view.underlays
        if v.placement_id in then and now.get(v.placement_id) == then[v.placement_id]
    )
    update["view"] = current.view.model_copy(update={"hidden_grid_ids": hidden, "underlays": views})
    return revalidated(current.model_copy(update=update))


class History:
    def __init__(self, max_entries: int = HISTORY_MAX_ENTRIES) -> None:
        self._undo: deque[HistoryEntry] = deque(maxlen=max_entries)
        self._redo: list[HistoryEntry] = []
        self._revision = 0

    def record(self, label: str, before: Project, after: Project) -> None:
        """A new edit: clears the redo stack."""
        self._undo.append(HistoryEntry(label, before, after))
        self._redo.clear()
        self._revision += 1

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._revision += 1

    def undo(self, current: Project) -> tuple[Project, str]:
        if not self._undo:
            raise HistoryError("nothing to undo")
        entry = self._undo[-1]
        self._require_matches(current, entry.after)
        self._undo.pop()
        self._redo.append(entry)
        self._revision += 1
        return restored(current, entry.before), entry.label

    def redo(self, current: Project) -> tuple[Project, str]:
        if not self._redo:
            raise HistoryError("nothing to redo")
        entry = self._redo[-1]
        self._require_matches(current, entry.before)
        self._redo.pop()
        self._undo.append(entry)
        self._revision += 1
        return restored(current, entry.after), entry.label

    def state(self) -> HistoryState:
        undo = self._undo[-1].label if self._undo else None
        redo = self._redo[-1].label if self._redo else None
        return HistoryState(undo is not None, redo is not None, undo, redo, self._revision)

    def _require_matches(self, current: Project, expected: Project) -> None:
        """Guard: a model edit that bypassed the history would make undo drop it."""
        if model_changed(current, expected):
            self.clear()
            raise HistoryError("the undo history no longer matches the model; it was cleared")
