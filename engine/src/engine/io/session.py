"""The open project of one engine session: lock, snapshots, recovery (spec 08 steps 1-2).

Rules (founder, unit 3.2):
- One project open at a time; opening another while one is open is refused.
- Opening takes the lock. A lock held by a running process → "already open in another
  window"; a lock left by a dead process → the last session crashed (notice).
- A damaged main file opens from the newest valid backup with a notice; the damaged file
  is kept as `job-damaged-<time>.mtsd` and replaced by the next save.
- Snapshots: on open, at most one per `BACKUP_MIN_INTERVAL_s` while saving, and on close
  (only if something was saved since the last one).
- Creating over an existing file (`overwrite`, confirmed in the native Save dialog) is
  refused while that file is the open project or open in another window; a valid old file
  is snapshotted first, so it stays recoverable.
- Changing a design-affecting setting marks every designed result out of date.
- Edits mark the project unsaved and start the autosave countdown (`AutosaveTimer`). Close
  saves pending changes first, then releases the lock; if that save fails the project stays
  open.
- Every model edit is recorded in the undo history (`apply`); view-only edits (`edit`) are
  not. The history lives for the open session only (spec 10 step 1a).
- Underlay display geometry (spec 11 step 2) is held beside the model by drawing id and
  saved with it; drawing ids are never reused in a session, so undo finds its geometry.
- DXF inspections run as background jobs (`inspect_jobs`), never under the session lock.
- Underlay views (hidden layers, opacity, shown) are remembered by storey + drawing for the
  session, so undo and redo give a returning underlay its view back (founder, 2a-2).
"""

import os
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from engine.analysis.dependencies import refresh_status
from engine.analysis.run_results import RunOutput
from engine.drawings.catalog import CatalogCache
from engine.io.autosave import AUTOSAVE_DELAY_s, AUTOSAVE_MAX_WAIT_s, AutosaveTimer
from engine.io.backups import (
    Backup,
    BACKUP_MIN_INTERVAL_s,
    BackupThrottle,
    backups_folder,
    keep_damaged,
    list_backups,
    take_backup,
)
from engine.io.errors import ProjectFileError
from engine.io.history import History, HistoryState, model_changed
from engine.io.lock import LockState, ProjectInUseError, acquire_lock, lock_state, release_lock
from engine.io.project_store import (
    create_project,
    is_project_file,
    open_project,
    read_traces,
    read_underlay_geometry,
    require_project_path,
    save_project,
    save_project_as,
)
from engine.io.traces import StoredTrace, encode_trace
from engine.io.underlay_inspect import Inspections
from engine.io.underlay_jobs import InspectJobs
from engine.jobs.column_fixes import ColumnFixes
from engine.jobs.notes_child import NotesOrder
from engine.jobs.runner import AnalysisJobs, JobKind, JobOutput, JobStatus
from engine.model.commands import next_id
from engine.model.geometry import stack_storeys
from engine.model.project import ElementResult, Project, mark_results_out_of_date
from engine.model.settings import ProjectSettings, affects_design, design_only_kinds
from engine.model.underlay_commands import ViewMemory, remembered_views, with_remembered_views
from engine.model.underlays import DRAWING_PREFIX
from engine.reports.notes import Module, NotesHeader
from engine.reports.notes.coverage import Coverage, in_coverage
from engine.reports.sheet_content import Detail
from engine.validation.rules import validate


class AnalysisBlockedError(Exception):
    """The model check finds errors: analysis is refused (422)."""


class NotesRequestError(Exception):
    """The Structural Notes cannot be built as asked (422): unknown elements, or elements in
    the coverage out of date or not designed and not excluded."""


class SessionStateError(Exception):
    """The request does not fit the session state (none open, or one already open)."""


@dataclass(frozen=True)
class Opened:
    path: Path
    project: Project
    notice: str | None = None
    history: HistoryState = field(default_factory=HistoryState)


@dataclass(frozen=True)
class RecoveryInfo:
    lock: LockState
    backups: tuple[Backup, ...]


class SaveState(StrEnum):
    CLOSED = "closed"  # no project open
    SAVED = "saved"
    PENDING = "pending"  # edited, autosave counting down
    SAVING = "saving"
    ERROR = "error"  # the last save failed; retried after the autosave delay


@dataclass(frozen=True)
class SaveStatus:
    state: SaveState
    saved_at: datetime | None = None
    message: str | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def local_time_text(when: datetime) -> str:
    """How times appear in notices: the engine runs on the user's machine, so local time."""
    return when.astimezone().strftime("%d %b %Y %H:%M:%S")


DESIGNED = frozenset({"pass", "fail", "override_fail"})  # run statuses of a design


class ProjectSession:
    def __init__(
        self,
        clock: Callable[[], datetime] = _utc_now,
        backup_interval_s: float = BACKUP_MIN_INTERVAL_s,
        autosave_delay_s: float = AUTOSAVE_DELAY_s,
        autosave_max_wait_s: float = AUTOSAVE_MAX_WAIT_s,
    ) -> None:
        self.lock = threading.RLock()
        self._autosave = AutosaveTimer(self._autosave_now, autosave_delay_s, autosave_max_wait_s)
        self._dirty = False
        self._status = SaveStatus(SaveState.CLOSED)
        self._clock = clock
        self._throttle = BackupThrottle(backup_interval_s)
        self.path: Path | None = None
        self.project: Project | None = None
        self.notice: str | None = None
        self._main_damaged = False  # opened from a backup; the next save replaces the file
        self._saved_since_backup = False
        self._history = History()
        self._geometry: dict[str, bytes] = {}  # underlay geometry by drawing id
        # Calc traces by element id (spec 17 step 2b); traces of deleted elements are kept
        # (an undo of the delete finds them) and pruned only on open and close.
        self._traces: dict[str, StoredTrace] = {}
        self.analysis_jobs = AnalysisJobs(self._store_job)
        self.column_fixes = ColumnFixes()  # spec 20 step 2c: fixes of failing columns
        self.drawings = CatalogCache()  # spec 26 step 2: drawings of the current project
        self.inspections = Inspections()
        self.inspect_jobs = InspectJobs(self.inspections)
        self._view_memory: ViewMemory = {}

    def current(self) -> Opened:
        if self.path is None or self.project is None:
            raise SessionStateError("no project is open")
        return Opened(self.path, self.project, self.notice, self._history.state())

    def create(self, path: Path, settings: ProjectSettings, overwrite: bool = False) -> Opened:
        with self.lock:
            if self.path is not None and _same_file(self.path, path):
                raise SessionStateError(
                    f"{path.name} is the open project; close it before replacing it"
                )
            self._require_closed()
            require_project_path(path)
            if path.exists() and not overwrite:
                raise ProjectFileError(f"{path.name} already exists")
            if lock_state(path) is LockState.IN_USE:
                raise ProjectInUseError(
                    f"{path.name} is open in another window; close it there before replacing it"
                )
            now = self._clock()
            if overwrite and is_project_file(path):
                take_backup(path, now)  # the replaced project stays recoverable
            project = create_project(path, settings, now=now, overwrite=overwrite)
            acquire_lock(path, now)
            return self._set(path, project, None, {}, {})

    def open(self, path: Path) -> Opened:
        with self.lock:
            self._require_closed()
            require_project_path(path)
            if not path.is_file():
                raise ProjectFileError(f"{path.name} was not found")
            now = self._clock()
            found = acquire_lock(path, now)
            try:
                project, geometry, traces, notice, damaged = self._read_or_fall_back(path, now)
            except BaseException:
                release_lock(path)
                raise
            if found is LockState.CRASHED and not damaged:
                notice = (
                    f"The last session did not close cleanly. Opened the latest autosave"
                    f" ({local_time_text(project.meta.modified)})."
                )
            if not damaged:
                self._snapshot(path, now)
            self._main_damaged = damaged
            return self._set(path, project, notice, geometry, traces)

    def recover(self, path: Path, backup_name: str | None = None) -> Opened:
        """Replace the main file with a snapshot (the newest valid one, or `backup_name`)."""
        with self.lock:
            self._require_closed()
            require_project_path(path)
            if not path.is_file():
                raise ProjectFileError(f"{path.name} was not found")
            backup = self._pick_backup(path, backup_name)
            now = self._clock()
            acquire_lock(path, now)
            try:
                project = open_project(backup.path)
                geometry = read_underlay_geometry(backup.path)
                traces = read_traces(backup.path)
                if is_project_file(path):
                    take_backup(path, now)  # the file as it was stays recoverable
                else:
                    keep_damaged(path, now)
                saved = save_project(
                    path, project, now=now, allow_damaged=True, geometry=geometry, traces=traces
                )
            except BaseException:
                release_lock(path)
                raise
            self._throttle.taken(now)
            notice = f"Recovered the snapshot from {local_time_text(backup.saved_at)}."
            return self._set(path, saved, notice, geometry, traces)

    def apply_run(self, output: RunOutput, only: Collection[str] | None = None) -> tuple[str, ...]:
        """Store a run's results and calc traces (encoded here); see `apply_results`."""
        traces = {k: encode_trace(output.hashes[k], v) for k, v in output.steps.items()}
        return self.apply_results(output.results, traces, only)

    def apply_results(
        self,
        results: Sequence[ElementResult],
        traces: Mapping[str, StoredTrace],
        only: Collection[str] | None = None,
    ) -> tuple[str, ...]:
        """Store results and traces for the elements that still exist (and are in `only`,
        when given), then mark what was edited since the run's snapshot out of date. Not an
        undoable edit: results are not the model. Returns the ids written."""
        with self.lock:
            project = self.current().project
            existing = {e.id for e in project.elements}
            written = {
                r.element_id: r
                for r in results
                if r.element_id in existing and (only is None or r.element_id in only)
            }
            for element_id in written:
                if element_id in traces:
                    self._traces[element_id] = traces[element_id]
            kept = tuple(r for r in project.results if r.element_id not in written)
            updated = project.model_copy(update={"results": (*kept, *written.values())})
            self.edit(refresh_status(updated)[0])
            return tuple(written)

    def start_analysis(self, kind: JobKind) -> JobStatus:
        """Analyse the building in a child process (spec 17 step 2b-2). Refused while the
        model check finds errors (as the UI's gate) and, for a re-run, when nothing is out of
        date. A re-run analyses the whole building (loads flow through it) and stores only
        the elements that were out of date or had no result. A design job (spec 18) also
        designs the beams from the same takedown."""
        with self.lock:
            project = self.current().project
            report = validate(project)
            errors = report.error_count
            if errors:
                noun = "error" if errors == 1 else "errors"
                raise AnalysisBlockedError(
                    f"the model has {errors} {noun}; fix them before analysing (see Model check)"
                )
            only: frozenset[str] | None = None
            if kind == "rerun_stale":
                status = {r.element_id: r.status for r in project.results}
                only = frozenset(
                    e.id
                    for e in project.elements
                    if status.get(e.id, "out_of_date") == "out_of_date"
                )
                if not only:
                    raise SessionStateError("nothing is out of date")
            # a re-run designs again once beams have been designed (spec 18)
            designed = any(r.run_status in DESIGNED for r in project.results)
            design = kind == "design" or (kind == "rerun_stale" and designed)
            return self.analysis_jobs.start(
                kind, project.model_dump_json(), only, report.warning_count, design
            )

    def start_notes(
        self,
        coverage: Coverage,
        element_ids: Sequence[str],
        modules: Sequence[Module],
        detail: Detail,
        exclude: bool,
        header: NotesHeader,
        explanations: bool = False,
    ) -> JobStatus:
        """Build the Structural Notes in a child process (spec 24 step 24a-2) from the
        project, its stored results and traces as they are now; the book records this model
        revision. Elements in the coverage out of date or not designed refuse the build
        unless `exclude` (only the coverage counts, as the bar bending schedule filter)."""
        with self.lock:
            opened = self.current()
            project = opened.project
            known = {e.id for e in project.elements}
            unknown = [x for x in element_ids if x not in known]
            if unknown:
                raise NotesRequestError(f"no element {', '.join(unknown)}")
            if coverage == "selected" and not element_ids:
                raise NotesRequestError("choose the elements to print")
            results = {r.element_id: r for r in project.results}
            problems: dict[str, str] = {}
            for x in in_coverage(project, coverage, element_ids):
                r = results.get(x)
                if r is None or "design" not in r.data or x not in self._traces:
                    problems[x] = "not designed"
                elif r.status == "out_of_date":
                    problems[x] = "out of date"
            if problems and not exclude:
                listed = ", ".join(f"{k} ({v})" for k, v in problems.items())
                raise NotesRequestError(
                    f"not ready for the book: {listed}; re-run Design or exclude them"
                )
            revision = opened.history.model_revision
            traces = {k: v for k, v in self._traces.items() if k not in problems}
            order = NotesOrder(
                coverage,
                tuple(element_ids),
                problems,
                tuple(modules),
                detail,
                replace(header, model_revision=revision),
                explanations,
            )
            return self.analysis_jobs.start_notes(
                project.model_dump_json(), traces, order, revision
            )

    def _store_job(self, output: JobOutput) -> int:
        return len(self.apply_results(output.results, output.traces, output.only))

    def trace(self, element_id: str) -> StoredTrace | None:
        with self.lock:
            self.current()
            return self._traces.get(element_id)

    def _prune_traces(self, project: Project) -> bool:
        """Drop traces of elements no longer in `project`; True when any were dropped."""
        existing = {e.id for e in project.elements}
        gone = [k for k in self._traces if k not in existing]
        for k in gone:
            del self._traces[k]
        return bool(gone)

    def status(self) -> SaveStatus:
        """Read without the lock, so "saving" shows while a save holds it."""
        return self._status

    def edit(self, project: Project) -> None:
        """Replace the open project and autosave, without recording it in the undo history.

        For view-only changes (hidden grids, tree state) and for undo/redo themselves; model
        edits go through `apply`.
        """
        with self.lock:
            self.current()
            self.project = project
            self._view_memory |= remembered_views(project)
            self._dirty = True
            self._status = SaveStatus(SaveState.PENDING, self._status.saved_at)
            self._autosave.edited()

    def apply(self, label: str, project: Project) -> None:
        """A model edit: record it in the undo history (when the model changed), then edit."""
        with self.lock:
            current = self.current().project
            if model_changed(current, project):
                self._history.record(label, current, project)
            self.edit(refresh_status(project)[0])

    def undo(self) -> str:
        """Put back the model before the last edit; returns that edit's label."""
        with self.lock:
            project, label = self._history.undo(self.current().project)
            self.edit(refresh_status(with_remembered_views(project, self._view_memory))[0])
            return label

    def redo(self) -> str:
        with self.lock:
            project, label = self._history.redo(self.current().project)
            self.edit(refresh_status(with_remembered_views(project, self._view_memory))[0])
            return label

    def new_drawing_id(self) -> str:
        """An underlay drawing id not used in the project or anywhere in this session."""
        project = self.current().project
        return next_id(
            DRAWING_PREFIX, [*self._geometry, *(d.id for d in project.underlay_drawings)]
        )

    def add_geometry(self, drawing_id: str, geometry: bytes) -> None:
        with self.lock:
            if drawing_id in self._geometry:
                raise SessionStateError(f"underlay drawing {drawing_id} already has geometry")
            self._geometry[drawing_id] = geometry

    def geometry(self, drawing_id: str) -> bytes:
        """Compressed geometry of an underlay drawing of the open project."""
        project = self.current().project
        if drawing_id not in {d.id for d in project.underlay_drawings}:
            raise KeyError(drawing_id)
        return self._geometry[drawing_id]

    def update_settings(self, settings: ProjectSettings) -> int:
        """Replace the project settings; returns how many results became out of date."""
        with self.lock:
            project = self.current().project
            if settings == project.settings:
                return 0
            marked = 0
            if affects_design(project.settings, settings):
                # slab and column detailing are design-only (founder): they mark those alone
                kinds = design_only_kinds(project.settings, settings)
                only = (
                    None if kinds is None else {e.id for e in project.elements if e.kind in kinds}
                )
                project, marked = mark_results_out_of_date(project, only)
            # A new base level restacks every storey level (unit 3.4).
            storeys = stack_storeys(settings.base_level_mm, project.storeys)
            changed = project.model_copy(update={"settings": settings, "storeys": storeys})
            self.apply("Change settings", changed)
            return marked

    def save(self) -> Project:
        """Save now (Ctrl+S, and every autosave)."""
        with self.lock:
            self._autosave.cancel()
            return self._save_now()

    def save_as(self, path: Path, overwrite: bool = False) -> Opened:
        """Write the open project, with its unsaved changes, to `path` and continue there.

        Atomic like every save. The new file takes the lock (refused while open in another
        window) and its own backups folder; the old file is left as last saved (pending
        changes go to the new file only), gets its closing snapshot and is unlocked. The
        undo history stays: Save As is not a model change. Saving onto the open file is
        an ordinary save.
        """
        with self.lock:
            current = self.current()
            require_project_path(path)
            if _same_file(current.path, path):
                self.save()
                return self.current()
            if path.exists() and not overwrite:
                raise ProjectFileError(f"{path.name} already exists")
            if lock_state(path) is LockState.IN_USE:
                raise ProjectInUseError(
                    f"{path.name} is open in another window; close it there before replacing it"
                )
            self._autosave.cancel()
            now = self._clock()
            acquire_lock(path, now)
            try:
                if overwrite and is_project_file(path):
                    take_backup(path, now)  # the replaced project stays recoverable
                geometry = {d.id: self._geometry[d.id] for d in current.project.underlay_drawings}
                saved = save_project_as(
                    path,
                    current.project,
                    now=now,
                    overwrite=overwrite,
                    geometry=geometry,
                    traces=self._traces,
                )
            except BaseException:
                release_lock(path)
                if self._dirty:
                    self._autosave.edited()  # still unsaved: keep the countdown
                raise
            old = current.path
            if self._saved_since_backup and not self._main_damaged:
                self._snapshot(old, now)
            release_lock(old)
            self.path, self.project, self.notice = path, saved, None
            self._dirty = False
            self._main_damaged = False
            self._status = SaveStatus(SaveState.SAVED, saved.meta.modified)
            self._throttle.last_at = None
            self._snapshot(path, now)  # the new file's backups start here
            return self.current()

    def flush(self) -> None:
        """Save pending changes now, if any."""
        with self.lock:
            self._autosave.cancel()
            if self._dirty:
                self._save_now()

    def shutdown(self) -> None:
        """Engine exit: save and close if possible; on failure the lock stays (crash)."""
        try:
            self.close()
        except Exception:  # exiting anyway; the lock left behind marks the crash
            return

    def _autosave_now(self) -> None:
        with self.lock:
            if not self._dirty or self.path is None:
                return
            try:
                self._save_now()
            except (ProjectFileError, OSError):
                self._autosave.retry()

    def _save_now(self) -> Project:
        current = self.current()
        self._status = SaveStatus(SaveState.SAVING, self._status.saved_at)
        try:
            now = self._clock()
            geometry = {d.id: self._geometry[d.id] for d in current.project.underlay_drawings}
            saved = save_project(
                current.path,
                current.project,
                now=now,
                allow_damaged=self._main_damaged,
                geometry=geometry,
                traces=self._traces,
            )
        except (ProjectFileError, OSError) as error:
            self._status = SaveStatus(
                SaveState.ERROR, self._status.saved_at, f"Autosave failed: {error}"
            )
            raise
        except Exception as error:  # any other failure: never left showing "Saving…" (unit 3.2)
            failure = ProjectFileError(
                f"{current.path.name} could not be saved ({type(error).__name__}: {error})"
            )
            self._status = SaveStatus(
                SaveState.ERROR, self._status.saved_at, f"Autosave failed: {failure}"
            )
            raise failure from error
        self._dirty = False
        self._status = SaveStatus(SaveState.SAVED, saved.meta.modified)
        self._main_damaged = False
        self.project = saved
        self.notice = None  # it described the open; the file is now current
        self._saved_since_backup = True
        if self._throttle.due(now):
            self._snapshot(current.path, now)
        return saved

    def close(self) -> bool:
        """Save pending changes, snapshot, release the lock; False when none was open.

        If the pending save fails the project stays open and the error is raised.
        """
        with self.lock:
            if self.path is None:
                return False
            self.analysis_jobs.cancel_all()  # a running analysis is of this project
            if self.project is not None and self._prune_traces(self.project):
                self._dirty = True  # the pruned traces are saved with the closing flush
            try:
                self.flush()
            except (ProjectFileError, OSError) as error:
                raise ProjectFileError(
                    f"{self.path.name} could not be saved before closing ({error});"
                    " the project is still open"
                ) from None
            if self._saved_since_backup and not self._main_damaged:
                self._snapshot(self.path, self._clock())
            release_lock(self.path)
            self.path, self.project, self.notice = None, None, None
            self._history.clear()
            self._geometry = {}
            self._traces = {}
            self.inspect_jobs.cancel_all()
            self.column_fixes.stop()
            self.drawings.clear()
            self.inspections.clear()
            self._view_memory = {}
            self._main_damaged = False
            self._throttle.last_at = None
            self._status = SaveStatus(SaveState.CLOSED)
            return True

    @staticmethod
    def recovery_info(path: Path) -> RecoveryInfo:
        require_project_path(path)
        return RecoveryInfo(lock_state(path), tuple(list_backups(path)))

    def _require_closed(self) -> None:
        if self.path is not None:
            raise SessionStateError(f"a project is already open ({self.path.name}); close it first")

    def _set(
        self,
        path: Path,
        project: Project,
        notice: str | None,
        geometry: dict[str, bytes],
        traces: dict[str, StoredTrace],
    ) -> Opened:
        self.path, self.project, self.notice = path, project, notice
        self._geometry = dict(geometry)
        self._traces = dict(traces)
        self._prune_traces(project)
        self.analysis_jobs.cancel_all()
        self.inspect_jobs.cancel_all()
        self.column_fixes.stop()
        self.drawings.clear()
        self.inspections.clear()
        self._view_memory = remembered_views(project)
        self._history.clear()
        self._dirty = False
        self._status = SaveStatus(SaveState.SAVED, project.meta.modified)
        return self.current()

    def _snapshot(self, path: Path, now: datetime) -> None:
        take_backup(path, now)
        self._throttle.taken(now)
        self._saved_since_backup = False

    def _read_or_fall_back(
        self, path: Path, now: datetime
    ) -> tuple[Project, dict[str, bytes], dict[str, StoredTrace], str | None, bool]:
        try:
            project = open_project(path)
            return project, read_underlay_geometry(path), read_traces(path), None, False
        except ProjectInUseError:
            raise
        except ProjectFileError as error:
            backup = _newest_valid(path)
            if backup is None:
                raise ProjectFileError(f"{error}; no valid backup was found") from None
            project = open_project(backup.path)
            geometry = read_underlay_geometry(backup.path)
            traces = read_traces(backup.path)
            kept = keep_damaged(path, now)
            notice = (
                f"{path.name} could not be read ({error}). Opened the backup from"
                f" {local_time_text(backup.saved_at)}; it replaces the damaged file on the"
                f" next save. The damaged file is kept as {backups_folder(path).name}/{kept.name}."
            )
            return project, geometry, traces, notice, True

    @staticmethod
    def _pick_backup(path: Path, backup_name: str | None) -> Backup:
        backups = list_backups(path)
        if backup_name is None:
            backup = _newest_valid(path)
            if backup is None:
                raise ProjectFileError(f"{path.name}: no valid backup was found")
            return backup
        for b in backups:
            if b.path.name == backup_name:
                return b
        raise ProjectFileError(f"{path.name}: no backup named {backup_name}")


def _same_file(first: Path, second: Path) -> bool:
    """Same path after resolving; case-insensitive on Windows."""
    return os.path.normcase(first.resolve()) == os.path.normcase(second.resolve())


def _newest_valid(path: Path) -> Backup | None:
    return next((b for b in list_backups(path) if is_project_file(b.path)), None)
