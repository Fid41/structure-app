"""The open project of one engine session: lock, snapshots, recovery (spec 08 steps 1-2).

Rules (founder, unit 3.2):
- One project open at a time; opening another while one is open is refused.
- Opening takes the lock. A lock held by a running process → "already open in another
  window"; a lock left by a dead process → the last session crashed (notice).
- A damaged main file opens from the newest valid backup with a notice; the damaged file
  is kept as `job-damaged-<time>.mtsd` and replaced by the next save.
- Snapshots: on open, at most one per `BACKUP_MIN_INTERVAL_s` while saving, and on close
  (only if something was saved since the last one).
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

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
from engine.io.lock import LockState, ProjectInUseError, acquire_lock, lock_state, release_lock
from engine.io.project_store import (
    create_project,
    is_project_file,
    open_project,
    require_project_path,
    save_project,
)
from engine.model.project import Project
from engine.model.settings import ProjectSettings


class SessionStateError(Exception):
    """The request does not fit the session state (none open, or one already open)."""


@dataclass(frozen=True)
class Opened:
    path: Path
    project: Project
    notice: str | None = None


@dataclass(frozen=True)
class RecoveryInfo:
    lock: LockState
    backups: tuple[Backup, ...]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def local_time_text(when: datetime) -> str:
    """How times appear in notices: the engine runs on the user's machine, so local time."""
    return when.astimezone().strftime("%d %b %Y %H:%M:%S")


class ProjectSession:
    def __init__(
        self,
        clock: Callable[[], datetime] = _utc_now,
        backup_interval_s: float = BACKUP_MIN_INTERVAL_s,
    ) -> None:
        self.lock = threading.RLock()
        self._clock = clock
        self._throttle = BackupThrottle(backup_interval_s)
        self.path: Path | None = None
        self.project: Project | None = None
        self.notice: str | None = None
        self._main_damaged = False  # opened from a backup; the next save replaces the file
        self._saved_since_backup = False

    def current(self) -> Opened:
        if self.path is None or self.project is None:
            raise SessionStateError("no project is open")
        return Opened(self.path, self.project, self.notice)

    def create(self, path: Path, settings: ProjectSettings) -> Opened:
        with self.lock:
            self._require_closed()
            now = self._clock()
            project = create_project(path, settings, now=now)
            acquire_lock(path, now)
            return self._set(path, project, None)

    def open(self, path: Path) -> Opened:
        with self.lock:
            self._require_closed()
            require_project_path(path)
            if not path.is_file():
                raise ProjectFileError(f"{path.name} was not found")
            now = self._clock()
            found = acquire_lock(path, now)
            try:
                project, notice, damaged = self._read_or_fall_back(path, now)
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
            return self._set(path, project, notice)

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
                if is_project_file(path):
                    take_backup(path, now)  # the file as it was stays recoverable
                else:
                    keep_damaged(path, now)
                saved = save_project(path, project, now=now, allow_damaged=True)
            except BaseException:
                release_lock(path)
                raise
            self._throttle.taken(now)
            notice = f"Recovered the snapshot from {local_time_text(backup.saved_at)}."
            return self._set(path, saved, notice)

    def save(self) -> Project:
        with self.lock:
            current = self.current()
            now = self._clock()
            saved = save_project(
                current.path, current.project, now=now, allow_damaged=self._main_damaged
            )
            self._main_damaged = False
            self.project = saved
            self.notice = None  # it described the open; the file is now current
            self._saved_since_backup = True
            if self._throttle.due(now):
                self._snapshot(current.path, now)
            return saved

    def close(self) -> bool:
        """Forget the open project; False when none was open."""
        with self.lock:
            if self.path is None:
                return False
            if self._saved_since_backup and not self._main_damaged:
                self._snapshot(self.path, self._clock())
            release_lock(self.path)
            self.path, self.project, self.notice = None, None, None
            self._main_damaged = False
            self._throttle.last_at = None
            return True

    @staticmethod
    def recovery_info(path: Path) -> RecoveryInfo:
        require_project_path(path)
        return RecoveryInfo(lock_state(path), tuple(list_backups(path)))

    def _require_closed(self) -> None:
        if self.path is not None:
            raise SessionStateError(f"a project is already open ({self.path.name}); close it first")

    def _set(self, path: Path, project: Project, notice: str | None) -> Opened:
        self.path, self.project, self.notice = path, project, notice
        return self.current()

    def _snapshot(self, path: Path, now: datetime) -> None:
        take_backup(path, now)
        self._throttle.taken(now)
        self._saved_since_backup = False

    def _read_or_fall_back(self, path: Path, now: datetime) -> tuple[Project, str | None, bool]:
        try:
            return open_project(path), None, False
        except ProjectInUseError:
            raise
        except ProjectFileError as error:
            backup = _newest_valid(path)
            if backup is None:
                raise ProjectFileError(f"{error}; no valid backup was found") from None
            project = open_project(backup.path)
            kept = keep_damaged(path, now)
            notice = (
                f"{path.name} could not be read ({error}). Opened the backup from"
                f" {local_time_text(backup.saved_at)}; it replaces the damaged file on the"
                f" next save. The damaged file is kept as {backups_folder(path).name}/{kept.name}."
            )
            return project, notice, True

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


def _newest_valid(path: Path) -> Backup | None:
    return next((b for b in list_backups(path) if is_project_file(b.path)), None)
