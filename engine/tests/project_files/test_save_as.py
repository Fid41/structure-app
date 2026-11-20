"""Save As (unit 3.5g-1, founder): atomic write to the new file, lock moves, autosave and
backups follow the new file, the old file is left as last saved."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engine.io.backups import backups_folder, list_backups
from engine.io.errors import ProjectFileError
from engine.io.lock import ProjectInUseError, acquire_lock, lock_path
from engine.io.project_store import create_project, open_project, save_project
from engine.io.session import ProjectSession
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

T0 = datetime(2026, 11, 20, 9, 0, 0, tzinfo=UTC)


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


def project_file(path: Path) -> Path:
    create_project(path, ProjectSettings(), now=CREATED)
    save_project(path, full_project(), now=CREATED)
    return path


def renamed(project: Project, name: str) -> Project:
    return project.model_copy(
        update={"settings": project.settings.model_copy(update={"name": name})}
    )


def edited(session: ProjectSession, name: str) -> None:
    assert session.project is not None
    session.apply("Change settings", renamed(session.project, name))


def test_save_as_writes_the_unsaved_project_and_continues_there(
    session: ProjectSession, tmp_path: Path, clock: Clock
) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    edited(session, "Block B")  # unsaved
    clock.advance(10)
    new = tmp_path / "other" / "copy.mtsd"
    new.parent.mkdir()
    opened = session.save_as(new)
    assert opened.path == new and session.path == new
    assert open_project(new).settings.name == "Block B"
    assert open_project(new) == opened.project
    # The original is left as last saved: the unsaved rename did not reach it.
    assert open_project(old).settings.name == full_project().settings.name
    assert session.status().state.value == "saved"
    # Only the new file's temp-free result is in its folder (atomic write).
    assert sorted(p.name for p in new.parent.iterdir()) == [
        "copy.mtsd",
        "copy.mtsd.backups",
        "copy.mtsd.lock",
    ]


def test_the_lock_moves_to_the_new_file(session: ProjectSession, tmp_path: Path) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    assert lock_path(old).exists()
    new = tmp_path / "copy.mtsd"
    session.save_as(new)
    assert not lock_path(old).exists()
    assert lock_path(new).exists()
    session.close()
    assert not lock_path(new).exists()


def test_backups_and_autosave_follow_the_new_file(
    session: ProjectSession, tmp_path: Path, clock: Clock
) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    old_backups = len(list_backups(old))
    new = tmp_path / "copy.mtsd"
    session.save_as(new)
    # The new file gets its own backups folder, starting with a snapshot now.
    assert backups_folder(new).name == "copy.mtsd.backups"
    assert len(list_backups(new)) == 1
    edited(session, "After save as")
    session.flush()  # what the autosave timer does
    assert open_project(new).settings.name == "After save as"
    assert open_project(old).settings.name == full_project().settings.name
    assert len(list_backups(old)) == old_backups  # nothing more written next to the old file


def test_closing_snapshot_of_the_old_file_when_saved_since(
    session: ProjectSession, tmp_path: Path, clock: Clock
) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    before = len(list_backups(old))
    edited(session, "Saved to the old file")
    clock.advance(1)
    session.save()  # within the throttle: no snapshot yet
    clock.advance(1)
    session.save_as(tmp_path / "copy.mtsd")
    # As on close: the old file's last save is snapshotted before it is let go.
    assert len(list_backups(old)) == before + 1


def test_undo_history_is_kept(session: ProjectSession, tmp_path: Path) -> None:
    session.open(project_file(tmp_path / "job.mtsd"))
    edited(session, "Renamed")
    opened = session.save_as(tmp_path / "copy.mtsd")
    assert opened.history.undo_label == "Change settings"
    session.undo()
    assert session.project is not None
    assert session.project.settings.name == full_project().settings.name


def test_existing_file_needs_overwrite(session: ProjectSession, tmp_path: Path) -> None:
    old = project_file(tmp_path / "job.mtsd")
    taken = project_file(tmp_path / "taken.mtsd")
    taken_before = taken.read_bytes()
    session.open(old)
    with pytest.raises(ProjectFileError, match=r"taken.mtsd already exists"):
        session.save_as(taken)
    assert session.path == old and lock_path(old).exists() and not lock_path(taken).exists()
    assert taken.read_bytes() == taken_before
    # With overwrite the replaced project is snapshotted first, then replaced.
    session.save_as(taken, overwrite=True)
    assert session.path == taken
    assert len(list_backups(taken)) == 2  # the replaced project, then the new start


def test_file_open_elsewhere_is_refused(session: ProjectSession, tmp_path: Path) -> None:
    old = project_file(tmp_path / "job.mtsd")
    other = project_file(tmp_path / "other.mtsd")
    acquire_lock(other, T0)  # this process is alive: "open in another window"
    session.open(old)
    with pytest.raises(ProjectInUseError, match=r"other.mtsd is open in another window"):
        session.save_as(other, overwrite=True)
    assert session.path == old and lock_path(old).exists()


def test_save_as_onto_the_open_file_is_a_save(session: ProjectSession, tmp_path: Path) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    edited(session, "Saved in place")
    session.save_as(old)
    assert session.path == old and lock_path(old).exists()
    assert open_project(old).settings.name == "Saved in place"


def test_bad_paths_and_no_project(session: ProjectSession, tmp_path: Path) -> None:
    with pytest.raises(Exception, match="no project is open"):
        session.save_as(tmp_path / "copy.mtsd")
    session.open(project_file(tmp_path / "job.mtsd"))
    with pytest.raises(ProjectFileError):
        session.save_as(tmp_path / "copy.txt")


def test_failed_write_keeps_the_old_file_open(
    session: ProjectSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = project_file(tmp_path / "job.mtsd")
    session.open(old)
    edited(session, "Unsaved")
    new = tmp_path / "copy.mtsd"

    def fail(*_args: object, **_kwargs: object) -> Project:
        raise ProjectFileError("copy.mtsd could not be written (disk full)")

    monkeypatch.setattr("engine.io.session.save_project_as", fail)
    with pytest.raises(ProjectFileError, match="disk full"):
        session.save_as(new)
    assert session.path == old and lock_path(old).exists()
    assert not lock_path(new).exists() and not new.exists()
    assert session.status().state.value == "pending"  # still unsaved, autosave still due
    monkeypatch.undo()
    session.close()
    assert open_project(old).settings.name == "Unsaved"
