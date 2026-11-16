"""Project session: snapshot throttling, crash and in-use detection, backup fallback, recovery
(spec 08 step 2)."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engine.io.backups import backups_folder, list_backups, take_backup
from engine.io.errors import ProjectFileError
from engine.io.lock import ProjectInUseError, lock_path
from engine.io.project_store import create_project, open_project, save_project
from engine.io.session import ProjectSession, SessionStateError
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

T0 = datetime(2026, 11, 16, 12, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def session(clock: Clock) -> ProjectSession:
    return ProjectSession(clock=clock)


def project_file(tmp_path: Path) -> Path:
    path = tmp_path / "job.mtsd"
    create_project(path, ProjectSettings(), now=CREATED)
    save_project(path, full_project(), now=CREATED)
    return path


def renamed(project: Project, name: str) -> Project:
    settings = project.settings.model_copy(update={"name": name})
    return project.model_copy(update={"settings": settings})


def edit(session: ProjectSession, name: str) -> None:
    """Stand-in for an editing command (spec 10): replace the open project."""
    assert session.project is not None
    session.project = renamed(session.project, name)


def dead_lock(path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    lock_path(path).write_text(json.dumps({"pid": process.pid, "opened": T0.isoformat()}))


# --- snapshots -----------------------------------------------------------------------


def test_open_takes_a_snapshot_before_any_edit(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    session.open(path)
    backups = list_backups(path)
    assert len(backups) == 1
    assert open_project(backups[0].path) == open_project(path)


def test_100_saves_within_a_minute_give_at_most_2_backups(
    tmp_path: Path, session: ProjectSession, clock: Clock
) -> None:
    """Founder: snapshots are throttled to one per 5 minutes while autosaving."""
    path = project_file(tmp_path)
    session.open(path)
    for i in range(100):
        clock.advance(0.6)
        edit(session, f"edit {i}")
        session.save()
    assert len(list_backups(path)) <= 2
    assert open_project(path).settings.name == "edit 99"


def test_saves_take_one_snapshot_per_5_minutes(
    tmp_path: Path, session: ProjectSession, clock: Clock
) -> None:
    path = project_file(tmp_path)
    session.open(path)  # snapshot 1
    clock.advance(299)
    session.save()
    assert len(list_backups(path)) == 1
    clock.advance(1)
    session.save()  # 300 s after the last: snapshot 2
    clock.advance(60)
    session.save()
    assert len(list_backups(path)) == 2


def test_close_takes_a_snapshot_only_after_a_save(
    tmp_path: Path, session: ProjectSession, clock: Clock
) -> None:
    path = project_file(tmp_path)
    session.open(path)
    assert session.close()
    assert len(list_backups(path)) == 1  # nothing saved since the open snapshot
    session.open(path)  # snapshot 2
    clock.advance(10)
    edit(session, "last edit")
    session.save()
    clock.advance(10)
    session.close()  # snapshot 3 holds the last save
    backups = list_backups(path)
    assert len(backups) == 3
    assert open_project(backups[0].path).settings.name == "last edit"


def test_many_sessions_keep_exactly_10_backups(
    tmp_path: Path, session: ProjectSession, clock: Clock
) -> None:
    path = project_file(tmp_path)
    for i in range(8):
        session.open(path)
        clock.advance(400)
        edit(session, f"session {i}")
        session.save()
        session.close()
        clock.advance(10)
    assert len(list_backups(path)) == 10


# --- lock: in use and crash ----------------------------------------------------------


def test_open_holds_the_lock_and_close_releases_it(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    session.open(path)
    assert lock_path(path).exists()
    session.close()
    assert not lock_path(path).exists()


def test_project_open_in_another_window_is_refused(tmp_path: Path, clock: Clock) -> None:
    path = project_file(tmp_path)
    first = ProjectSession(clock=clock)
    first.open(path)  # this process holds the lock
    second = ProjectSession(clock=clock)
    with pytest.raises(ProjectInUseError, match="already open in another window"):
        second.open(path)
    with pytest.raises(ProjectInUseError):
        second.recover(path)
    assert second.path is None
    assert lock_path(path).exists()  # still the first window's lock


def test_crashed_session_is_detected_with_a_notice(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    dead_lock(path)
    opened = session.open(path)
    assert opened.notice is not None
    assert opened.notice.startswith("The last session did not close cleanly.")
    assert "Opened the latest autosave" in opened.notice
    assert opened.project == open_project(path)


def test_clean_open_has_no_notice(tmp_path: Path, session: ProjectSession) -> None:
    assert session.open(project_file(tmp_path)).notice is None


def test_failed_open_releases_the_lock(tmp_path: Path, session: ProjectSession) -> None:
    path = tmp_path / "job.mtsd"
    path.write_text("not a project")
    with pytest.raises(ProjectFileError, match="no valid backup was found"):
        session.open(path)
    assert not lock_path(path).exists()
    assert session.path is None


def test_one_project_at_a_time(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    session.open(path)
    with pytest.raises(SessionStateError, match=r"already open \(job\.mtsd\); close it first"):
        session.open(path)
    session.close()
    with pytest.raises(SessionStateError, match="no project is open"):
        session.save()
    assert not session.close()


# --- damaged main file ---------------------------------------------------------------


def damaged_with_backups(tmp_path: Path, clock: Clock) -> tuple[Path, Project]:
    """A file with two snapshots ("first", then "second"), then the main file damaged."""
    path = project_file(tmp_path)
    session = ProjectSession(clock=clock)
    session.open(path)
    edit(session, "first")
    clock.advance(400)
    session.save()
    edit(session, "second")
    clock.advance(400)
    session.save()
    session.close()
    newest = open_project(list_backups(path)[0].path)
    path.write_bytes(b"\x00" * 100 + b"garbage")
    return path, newest


def test_damaged_file_opens_from_the_newest_backup_with_a_message(
    tmp_path: Path, clock: Clock
) -> None:
    path, newest = damaged_with_backups(tmp_path, clock)
    assert newest.settings.name == "second"
    session = ProjectSession(clock=clock)
    opened = session.open(path)
    assert opened.project == newest
    assert opened.notice is not None
    assert opened.notice.startswith("job.mtsd could not be read (job.mtsd is not a project file).")
    assert "Opened the backup from" in opened.notice
    assert "it replaces the damaged file on the next save" in opened.notice
    damaged = list(backups_folder(path).glob("job-damaged-*.mtsd"))
    assert len(damaged) == 1
    assert damaged[0].read_bytes().endswith(b"garbage")
    assert f"job.mtsd.backups/{damaged[0].name}" in opened.notice

    session.save()  # replaces the damaged main file
    assert open_project(path).settings == newest.settings
    session.close()
    assert ProjectSession(clock=clock).open(path).notice is None


def test_damaged_newest_backup_falls_back_to_the_next(tmp_path: Path, clock: Clock) -> None:
    path, _ = damaged_with_backups(tmp_path, clock)
    backups = list_backups(path)
    backups[0].path.write_text("also damaged")
    expected = open_project(backups[1].path)
    assert ProjectSession(clock=clock).open(path).project == expected


def test_no_valid_backup_is_a_clear_error(tmp_path: Path, clock: Clock) -> None:
    path, _ = damaged_with_backups(tmp_path, clock)
    for backup in list_backups(path):
        backup.path.write_text("damaged")
    with pytest.raises(
        ProjectFileError, match=r"^job\.mtsd is not a project file; no valid backup was found$"
    ):
        ProjectSession(clock=clock).open(path)


def test_close_without_saving_keeps_the_damaged_file_and_takes_no_snapshot(
    tmp_path: Path, clock: Clock
) -> None:
    path, _ = damaged_with_backups(tmp_path, clock)
    count = len(list_backups(path))
    session = ProjectSession(clock=clock)
    session.open(path)
    session.close()
    assert len(list_backups(path)) == count
    assert path.read_bytes().endswith(b"garbage")


# --- recover -------------------------------------------------------------------------


def test_recover_restores_the_newest_snapshot_and_keeps_the_file(
    tmp_path: Path, session: ProjectSession, clock: Clock
) -> None:
    path = project_file(tmp_path)
    take_backup(path, T0 - timedelta(hours=1))
    snapshot = open_project(path)
    save_project(path, renamed(snapshot, "later work"))
    opened = session.recover(path)
    assert opened.project.settings == snapshot.settings
    assert opened.notice is not None
    assert opened.notice.startswith("Recovered the snapshot from")
    assert open_project(path).settings == snapshot.settings
    kept = [open_project(b.path).settings.name for b in list_backups(path)]
    assert kept[0] == "later work"  # the file as it was is the newest snapshot


def test_recover_a_named_snapshot(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    older = take_backup(path, T0 - timedelta(hours=2))
    save_project(path, renamed(open_project(path), "newer"))
    take_backup(path, T0 - timedelta(hours=1))
    opened = session.recover(path, older.path.name)
    assert opened.project.settings.name == full_project().settings.name


def test_recover_a_damaged_file_keeps_the_damaged_copy(tmp_path: Path, clock: Clock) -> None:
    path, newest = damaged_with_backups(tmp_path, clock)
    opened = ProjectSession(clock=clock).recover(path)
    assert opened.project.settings == newest.settings
    assert len(list(backups_folder(path).glob("job-damaged-*.mtsd"))) == 1


def test_recover_errors(tmp_path: Path, session: ProjectSession) -> None:
    path = project_file(tmp_path)
    with pytest.raises(ProjectFileError, match="no valid backup was found"):
        session.recover(path)
    take_backup(path, T0)
    with pytest.raises(ProjectFileError, match=r"no backup named nope\.mtsd"):
        session.recover(path, "nope.mtsd")
    assert not lock_path(path).exists()


def test_recovery_info(tmp_path: Path) -> None:
    path = project_file(tmp_path)
    info = ProjectSession.recovery_info(path)
    assert info.lock == "none" and info.backups == ()
    take_backup(path, T0)
    dead_lock(path)
    info = ProjectSession.recovery_info(path)
    assert info.lock == "crashed"
    assert [b.saved_at for b in info.backups] == [T0]
    with pytest.raises(ProjectFileError, match=r"must end in \.mtsd"):
        ProjectSession.recovery_info(tmp_path / "job.txt")
