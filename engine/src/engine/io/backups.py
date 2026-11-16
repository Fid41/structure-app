"""Rolling project snapshots in a hidden `job.mtsd.backups/` folder (spec 08 §2, step 2).

Snapshots are throttled (founder, unit 3.2): one when a project is opened (before any
edit), at most one per `BACKUP_MIN_INTERVAL_s` while saving, and one on close. The newest
`BACKUP_COUNT` are kept. A damaged main file is kept as `job-damaged-<time>.mtsd`; those
copies are not counted and never pruned.
"""

import os
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BACKUP_COUNT = 10
BACKUP_MIN_INTERVAL_s = 300.0  # founder: one snapshot per 5 minutes while autosaving

_STAMP = "%Y%m%dT%H%M%S%fZ"
_FILE_ATTRIBUTE_HIDDEN = 0x2


@dataclass(frozen=True)
class Backup:
    path: Path
    saved_at: datetime  # UTC, from the file name


def backups_folder(project_path: Path) -> Path:
    return project_path.with_name(project_path.name + ".backups")


def list_backups(project_path: Path) -> list[Backup]:
    """Snapshots of `project_path`, newest first (damaged copies are not listed)."""
    folder = backups_folder(project_path)
    if not folder.is_dir():
        return []
    pattern = re.compile(rf"^{re.escape(project_path.stem)}-(\d{{8}}T\d{{12}})Z(?:-\d+)?\.mtsd$")
    found = []
    for file in folder.iterdir():
        match = pattern.match(file.name)
        if match:
            stamp = datetime.strptime(match.group(1) + "Z", _STAMP).replace(tzinfo=UTC)
            found.append(Backup(file, stamp))
    return sorted(found, key=lambda backup: (backup.saved_at, backup.path.name), reverse=True)


def take_backup(project_path: Path, now: datetime) -> Backup:
    """Copy the project file into the backups folder, then keep the newest `BACKUP_COUNT`."""
    target = _copy_in(project_path, f"{project_path.stem}-{_stamp(now)}")
    for old in list_backups(project_path)[BACKUP_COUNT:]:
        old.path.unlink(missing_ok=True)
    return Backup(target, now.astimezone(UTC))


def keep_damaged(project_path: Path, now: datetime) -> Path:
    """Keep a copy of a damaged main file; it is never pruned."""
    return _copy_in(project_path, f"{project_path.stem}-damaged-{_stamp(now)}")


class BackupThrottle:
    """Decides when a save also takes a snapshot."""

    def __init__(self, min_interval_s: float = BACKUP_MIN_INTERVAL_s) -> None:
        self.min_interval_s = min_interval_s
        self.last_at: datetime | None = None

    def due(self, now: datetime) -> bool:
        return self.last_at is None or (now - self.last_at).total_seconds() >= self.min_interval_s

    def taken(self, now: datetime) -> None:
        self.last_at = now


def _stamp(now: datetime) -> str:
    return now.astimezone(UTC).strftime(_STAMP)


def _copy_in(project_path: Path, base: str) -> Path:
    """Copy via a temp file and rename, so a half-written snapshot never looks valid."""
    folder = backups_folder(project_path)
    folder.mkdir(exist_ok=True)
    _hide(folder)
    target = folder / f"{base}.mtsd"
    n = 1
    while target.exists():  # two snapshots in the same microsecond
        target = folder / f"{base}-{n}.mtsd"
        n += 1
    temp = target.with_name(target.name + ".tmp")
    try:
        shutil.copyfile(project_path, temp)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return target


def _hide(folder: Path) -> None:
    """Hidden from the normal UI (spec 08 §2): Windows hidden attribute; no-op elsewhere."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(folder), _FILE_ATTRIBUTE_HIDDEN)
