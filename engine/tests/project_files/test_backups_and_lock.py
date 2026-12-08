"""Atomic save, snapshots and the lock file (spec 08 step 2)."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engine.io import project_store
from engine.io.backups import (
    BACKUP_COUNT,
    BACKUP_MIN_INTERVAL_s,
    BackupThrottle,
    backups_folder,
    keep_damaged,
    list_backups,
    take_backup,
)
from engine.io.errors import ProjectFileError
from engine.io.lock import (
    LockState,
    ProjectInUseError,
    acquire_lock,
    lock_path,
    lock_state,
    pid_running,
    release_lock,
)
from engine.io.project_store import create_project, open_project, save_project
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project
from project_files.power_cut import power_cut_while_writing

T0 = datetime(2026, 11, 16, 12, 0, 0, tzinfo=UTC)


def saved_file(path: Path) -> Project:
    create_project(path, ProjectSettings(), now=CREATED)
    return save_project(path, full_project(), now=CREATED)


# --- atomic save ---------------------------------------------------------------------


def test_crash_while_writing_leaves_the_old_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "job.mtsd"
    before = saved_file(path)
    power_cut_while_writing(monkeypatch, path)
    with pytest.raises(KeyboardInterrupt):
        save_project(path, before.model_copy(update={"results": ()}))
    monkeypatch.undo()
    assert open_project(path) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["job.mtsd"]


def other_session_replaces_its_file(folder: Path) -> None:
    """An autosave of another session in this process (parallel runs) is not touched by the
    patched rename: it neither fails nor counts as a call."""
    (folder / "other.tmp").write_text("x")
    os.replace(folder / "other.tmp", folder / "other.mtsd")
    assert (folder / "other.mtsd").read_text() == "x"
    (folder / "other.mtsd").unlink()


def test_failed_rename_leaves_the_old_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "job.mtsd"
    before = saved_file(path)

    real_replace = os.replace

    def refuse(src: str, dst: str) -> None:
        # Only this file: autosave timers of other sessions in the process replace theirs.
        if Path(dst) == path:
            raise PermissionError("file in use")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", refuse)
    monkeypatch.setattr(project_store, "_REPLACE_RETRY_s", 0.0)
    other_session_replaces_its_file(tmp_path)
    with pytest.raises(ProjectFileError, match=r"job\.mtsd could not be replaced: file in use"):
        save_project(path, before)
    monkeypatch.undo()
    assert open_project(path) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["job.mtsd"]


def test_rename_is_retried_while_another_program_holds_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "job.mtsd"
    before = saved_file(path)
    real_replace = os.replace
    calls: list[int] = []

    def busy_twice(src: str, dst: str) -> None:
        # Only this file: autosave timers of other sessions in the process replace theirs.
        if Path(dst) == path:
            calls.append(1)
            if len(calls) <= 2:
                raise PermissionError("in use by another process")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", busy_twice)
    monkeypatch.setattr(project_store, "_REPLACE_RETRY_s", 0.0)
    other_session_replaces_its_file(tmp_path)
    saved = save_project(path, before.model_copy(update={"results": ()}))
    monkeypatch.undo()
    assert len(calls) == 3
    assert open_project(path) == saved


def test_save_refuses_a_damaged_file_unless_allowed(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    path.write_text("damaged")
    with pytest.raises(ProjectFileError, match="not a project file"):
        save_project(path, full_project())
    saved = save_project(path, full_project(), allow_damaged=True)
    assert open_project(path) == saved


def test_stale_temp_file_is_replaced(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_file(path)
    (tmp_path / "job.mtsd.tmp").write_text("left over from a crash")
    saved = save_project(path, full_project())
    assert open_project(path) == saved
    assert not (tmp_path / "job.mtsd.tmp").exists()


# --- snapshots -----------------------------------------------------------------------


def test_backup_is_a_copy_in_the_backups_folder(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_file(path)
    backup = take_backup(path, T0)
    assert backup.path.parent == backups_folder(path) == tmp_path / "job.mtsd.backups"
    assert backup.path.name == "job-20261116T120000000000Z.mtsd"
    assert backup.saved_at == T0
    assert open_project(backup.path) == saved


def test_exactly_ten_backups_are_kept_newest_first(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_file(path)
    times = [T0 + timedelta(minutes=5 * i) for i in range(13)]
    for when in times:
        take_backup(path, when)
    backups = list_backups(path)
    assert BACKUP_COUNT == 10
    assert len(backups) == 10
    assert [b.saved_at for b in backups] == sorted(times, reverse=True)[:10]
    assert len(list(backups_folder(path).glob("*.mtsd"))) == 10


def test_same_instant_backups_do_not_collide(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_file(path)
    first, second = take_backup(path, T0), take_backup(path, T0)
    assert first.path != second.path
    assert len(list_backups(path)) == 2


def test_damaged_copies_are_not_counted_or_pruned(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_file(path)
    damaged = keep_damaged(path, T0)
    assert damaged.name == "job-damaged-20261116T120000000000Z.mtsd"
    for i in range(15):
        take_backup(path, T0 + timedelta(minutes=i))
    assert len(list_backups(path)) == 10
    assert damaged.exists()
    assert damaged not in [b.path for b in list_backups(path)]


def test_unrelated_files_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_file(path)
    folder = backups_folder(path)
    folder.mkdir()
    (folder / "notes.txt").write_text("x")
    (folder / "other-20261116T120000000000Z.mtsd").write_text("x")
    (folder / "job-20261116T120000000000Z.mtsd.tmp").write_text("x")
    assert list_backups(path) == []
    assert list_backups(tmp_path / "never.mtsd") == []


@pytest.mark.skipif(sys.platform != "win32", reason="hidden attribute is Windows only")
def test_backups_folder_is_hidden_on_windows(tmp_path: Path) -> None:
    import ctypes

    path = tmp_path / "job.mtsd"
    saved_file(path)
    take_backup(path, T0)
    attributes = ctypes.windll.kernel32.GetFileAttributesW(str(backups_folder(path)))
    assert attributes & 0x2


def test_throttle() -> None:
    assert BACKUP_MIN_INTERVAL_s == 300
    throttle = BackupThrottle()
    assert throttle.due(T0)
    throttle.taken(T0)
    assert not throttle.due(T0 + timedelta(seconds=299.9))
    assert throttle.due(T0 + timedelta(seconds=300))


# --- lock file -----------------------------------------------------------------------


def write_lock(path: Path, pid: int) -> None:
    lock_path(path).write_text(json.dumps({"pid": pid, "opened": T0.isoformat()}))


def finished_pid() -> int:
    """The id of a process that has already exited."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def test_no_lock(tmp_path: Path) -> None:
    assert lock_state(tmp_path / "job.mtsd") is LockState.NONE


def test_acquire_and_release(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    assert acquire_lock(path, T0) is LockState.NONE
    record = json.loads(lock_path(path).read_text())
    assert record == {"pid": os.getpid(), "opened": T0.isoformat()}
    assert lock_state(path) is LockState.IN_USE  # this process is running
    release_lock(path)
    assert not lock_path(path).exists()
    release_lock(path)  # no lock: nothing to do


def test_lock_of_a_running_process_means_in_use(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        write_lock(path, other.pid)
        assert pid_running(other.pid)
        assert lock_state(path) is LockState.IN_USE
        with pytest.raises(ProjectInUseError, match=r"job\.mtsd is already open in another window"):
            acquire_lock(path, T0)
        assert json.loads(lock_path(path).read_text())["pid"] == other.pid  # untouched
    finally:
        other.kill()
        other.wait()
    assert lock_state(path) is LockState.CRASHED


def test_lock_of_a_dead_process_means_crashed(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    pid = finished_pid()
    assert not pid_running(pid)
    write_lock(path, pid)
    assert lock_state(path) is LockState.CRASHED
    assert acquire_lock(path, T0) is LockState.CRASHED
    assert json.loads(lock_path(path).read_text())["pid"] == os.getpid()


@pytest.mark.parametrize("content", ["", "not json", '{"pid": "x"}', "[1]", '{"other": 1}'])
def test_unreadable_lock_means_crashed(tmp_path: Path, content: str) -> None:
    path = tmp_path / "job.mtsd"
    lock_path(path).write_text(content)
    assert lock_state(path) is LockState.CRASHED


@pytest.mark.parametrize("pid", [0, -1])
def test_impossible_pids_are_not_running(pid: int) -> None:
    assert not pid_running(pid)
