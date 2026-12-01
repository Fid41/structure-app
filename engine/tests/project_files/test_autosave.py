"""Autosave: debounce, status, flush on close, and a hard kill mid-session (spec 08 step 2)."""

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engine.io import project_store
from engine.io import session as session_module
from engine.io.autosave import AUTOSAVE_DELAY_s, AUTOSAVE_MAX_WAIT_s, AutosaveTimer
from engine.io.backups import list_backups
from engine.io.errors import ProjectFileError
from engine.io.lock import LockState, lock_path, lock_state
from engine.io.project_store import open_project
from engine.io.session import ProjectSession, SaveState
from engine.model.settings import ProjectSettings

# Timing-sensitive (timers, child processes, time bounds): run in the serial pass.
pytestmark = pytest.mark.timing

FAST_S = 0.05


def wait_for(condition: Callable[[], bool], timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def rename(session: ProjectSession, name: str) -> None:
    project = session.project
    assert project is not None
    settings = project.settings.model_copy(update={"name": name})
    session.edit(project.model_copy(update={"settings": settings}))


def saved_name(path: Path) -> str:
    return open_project(path).settings.name


@pytest.fixture
def fast(tmp_path: Path) -> tuple[ProjectSession, Path]:
    session = ProjectSession(autosave_delay_s=FAST_S, autosave_max_wait_s=10 * FAST_S)
    path = tmp_path / "job.mtsd"
    session.create(path, ProjectSettings(name="start"))
    return session, path


# --- timer ---------------------------------------------------------------------------


def test_defaults() -> None:
    assert AUTOSAVE_DELAY_s == 3.0
    assert AUTOSAVE_MAX_WAIT_s == 5.0


def test_a_burst_of_edits_gives_one_save() -> None:
    saves = threading.Semaphore(0)
    timer = AutosaveTimer(saves.release, delay_s=0.1)
    for _ in range(20):
        timer.edited()
        time.sleep(0.002)
    assert saves.acquire(timeout=2)
    time.sleep(0.2)
    assert not saves.acquire(blocking=False)
    assert not timer.pending


def test_continuous_editing_still_saves_by_the_max_wait() -> None:
    saved_at: list[float] = []
    timer = AutosaveTimer(lambda: saved_at.append(time.monotonic()), 0.2, max_wait_s=0.3)
    start = time.monotonic()
    while time.monotonic() - start < 1.0:  # an edit every 20 ms: the delay never runs out
        timer.edited()
        time.sleep(0.02)
    timer.cancel()
    assert len(saved_at) >= 2
    assert saved_at[0] - start < 0.3 + 0.15


def test_cancel_stops_the_countdown() -> None:
    saves: list[int] = []
    timer = AutosaveTimer(lambda: saves.append(1), delay_s=0.05)
    timer.edited()
    timer.cancel()
    time.sleep(0.15)
    assert saves == []


# --- session -------------------------------------------------------------------------


def test_status_follows_an_edit_to_saved(fast: tuple[ProjectSession, Path]) -> None:
    session, path = fast
    created = session.status()
    assert created.state is SaveState.SAVED
    rename(session, "edited")
    assert session.status().state is SaveState.PENDING
    assert session.status().saved_at == created.saved_at
    wait_for(lambda: session.status().state is SaveState.SAVED)
    assert session.status().saved_at is not None
    assert created.saved_at is not None
    assert session.status().saved_at >= created.saved_at  # type: ignore[operator]
    assert saved_name(path) == "edited"


def test_edit_is_on_disk_within_3_seconds(tmp_path: Path) -> None:
    """Spec 08: killing the app mid-edit loses no more than ~3 s of work."""
    session = ProjectSession()  # real 3 s delay
    path = tmp_path / "job.mtsd"
    session.create(path, ProjectSettings(name="start"))
    rename(session, "edited")
    edited_at = time.monotonic()
    # Watch the status, not the file: on Windows an open reader blocks the atomic rename.
    wait_for(lambda: session.status().state is SaveState.SAVED, timeout_s=6)
    assert time.monotonic() - edited_at < AUTOSAVE_DELAY_s + 0.5
    assert saved_name(path) == "edited"
    session.close()


def test_100_autosaves_within_a_minute_give_at_most_2_backups(tmp_path: Path) -> None:
    clock_now = [datetime(2026, 11, 16, 12, 0, tzinfo=UTC)]
    session = ProjectSession(clock=lambda: clock_now[0], autosave_delay_s=0.001)
    path = tmp_path / "job.mtsd"
    session.create(path, ProjectSettings())
    for i in range(100):
        clock_now[0] += timedelta(seconds=0.6)
        rename(session, f"edit {i}")
        wait_for(lambda: session.status().state is SaveState.SAVED)
    assert len(list_backups(path)) <= 2
    assert saved_name(path) == "edit 99"
    session.close()


def test_close_saves_pending_changes_then_releases_the_lock(
    fast: tuple[ProjectSession, Path],
) -> None:
    session, path = fast
    session._autosave.delay_s = 60  # the timer will not fire on its own
    rename(session, "last edit")
    assert session.close()
    assert saved_name(path) == "last edit"
    assert not lock_path(path).exists()
    assert session.status().state is SaveState.CLOSED


def test_failed_save_on_close_keeps_the_project_open(
    fast: tuple[ProjectSession, Path],
) -> None:
    session, path = fast
    session._autosave.delay_s = 60
    rename(session, "unsaved")
    path.unlink()
    with pytest.raises(ProjectFileError, match="could not be saved before closing"):
        session.close()
    assert session.path == path
    assert lock_path(path).exists()
    status = session.status()
    assert status.state is SaveState.ERROR
    assert status.message == "Autosave failed: job.mtsd was not found"


def test_autosave_failure_is_reported_and_retried(
    fast: tuple[ProjectSession, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    session, path = fast
    real_save = project_store.save_project
    attempts: list[int] = []

    def flaky(*args: object, **kwargs: object) -> object:
        attempts.append(1)
        if len(attempts) == 1:
            raise ProjectFileError("job.mtsd could not be replaced: disk full")
        return real_save(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("engine.io.session.save_project", flaky)
    rename(session, "retried")
    wait_for(lambda: session.status().state is SaveState.ERROR)
    assert session.status().message == (
        "Autosave failed: job.mtsd could not be replaced: disk full"
    )
    wait_for(lambda: session.status().state is SaveState.SAVED)
    assert saved_name(path) == "retried"
    assert len(attempts) == 2


class FailingClock:
    """A session clock that raises a non-file error once when armed (only this session)."""

    def __init__(self) -> None:
        self.armed = False

    def __call__(self) -> datetime:
        if self.armed:
            self.armed = False
            raise RuntimeError("unexpected bug")
        return datetime.now(UTC)


def test_any_save_error_is_reported_and_retried(tmp_path: Path) -> None:
    clock = FailingClock()
    session = ProjectSession(clock=clock, autosave_delay_s=FAST_S, autosave_max_wait_s=10 * FAST_S)
    path = tmp_path / "job.mtsd"
    session.create(path, ProjectSettings(name="start"))
    clock.armed = True
    rename(session, "after the bug")
    wait_for(lambda: session.status().state is SaveState.ERROR)
    assert session.status().message == (
        "Autosave failed: job.mtsd could not be saved (RuntimeError: unexpected bug)"
    )
    wait_for(lambda: session.status().state is SaveState.SAVED)  # retried, not stuck
    assert saved_name(path) == "after the bug"
    session.close()


def test_manual_save_with_any_error_is_a_file_error(tmp_path: Path) -> None:
    clock = FailingClock()
    session = ProjectSession(clock=clock, autosave_delay_s=3600, autosave_max_wait_s=3600)
    path = tmp_path / "job.mtsd"
    session.create(path, ProjectSettings(name="start"))
    rename(session, "edited")
    clock.armed = True
    with pytest.raises(ProjectFileError, match=r"could not be saved \(RuntimeError"):
        session.save()
    assert session.status().state is SaveState.ERROR  # never left "saving"
    session.save()
    assert session.status().state is SaveState.SAVED
    session.close()


def test_manual_save_cancels_the_countdown(fast: tuple[ProjectSession, Path]) -> None:
    session, path = fast
    session._autosave.delay_s = 60
    rename(session, "saved by hand")
    session.save()
    assert not session._autosave.pending
    assert session.status().state is SaveState.SAVED
    assert saved_name(path) == "saved by hand"


def test_shutdown_saves_and_releases(fast: tuple[ProjectSession, Path]) -> None:
    session, path = fast
    session._autosave.delay_s = 60
    rename(session, "at shutdown")
    session.shutdown()
    assert saved_name(path) == "at shutdown"
    assert not lock_path(path).exists()


def test_shutdown_that_cannot_save_leaves_the_lock(fast: tuple[ProjectSession, Path]) -> None:
    session, path = fast
    session._autosave.delay_s = 60
    rename(session, "lost")
    path.unlink()
    session.shutdown()  # does not raise
    assert lock_path(path).exists()


def test_edit_needs_an_open_project(fast: tuple[ProjectSession, Path]) -> None:
    session, _ = fast
    project = session.project
    assert project is not None
    session.close()
    with pytest.raises(session_module.SessionStateError):
        session.edit(project)
    assert session.status().state is SaveState.CLOSED


# --- hard kill (subprocess) ----------------------------------------------------------

EDITOR = """
import sys, time
from pathlib import Path
from engine.io.session import ProjectSession, SaveState
from engine.model.settings import ProjectSettings

path, delay_s = Path(sys.argv[1]), float(sys.argv[2])
session = ProjectSession(autosave_delay_s=delay_s)
session.create(path, ProjectSettings(name="start"))

def rename(name):
    project = session.project
    settings = project.settings.model_copy(update={"name": name})
    session.edit(project.model_copy(update={"settings": settings}))

rename("edit 1")
while session.status().state is not SaveState.SAVED:
    time.sleep(0.01)
print("saved edit 1", flush=True)
rename("edit 2")
print("made edit 2", flush=True)
time.sleep(120)
"""


def hard_kill(process: subprocess.Popen[str]) -> None:
    """Kill the whole process tree (on Windows the venv python.exe starts a child)."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False
        )
    else:
        process.kill()
    process.wait(timeout=10)


def run_editor(tmp_path: Path, wait_before_kill_s: float) -> None:
    """Run the editor script, wait after its second edit, then kill it hard."""
    script = tmp_path / "editor.py"
    script.write_text(EDITOR, encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, str(script), str(tmp_path / "job.mtsd"), str(AUTOSAVE_DELAY_s)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert process.stdout is not None
    try:
        lines = [process.stdout.readline().strip() for _ in range(2)]
        assert lines == ["saved edit 1", "made edit 2"], lines
        time.sleep(wait_before_kill_s)
    finally:
        hard_kill(process)
        process.stdout.close()


def test_kill_mid_edit_loses_only_the_unsaved_seconds(tmp_path: Path) -> None:
    """Killed right after an edit: the file holds the previous autosave; the crash is seen
    on the next open and the latest snapshot is recoverable."""
    path = tmp_path / "job.mtsd"
    run_editor(tmp_path, wait_before_kill_s=0)
    assert lock_state(path) is LockState.CRASHED
    assert saved_name(path) == "edit 1"  # only the edit of the last < 3 s is lost

    reopened = ProjectSession()
    opened = reopened.open(path)
    assert opened.project.settings.name == "edit 1"
    assert opened.notice is not None
    assert opened.notice.startswith("The last session did not close cleanly.")
    newest = list_backups(path)[0]
    assert open_project(newest.path).settings.name == "edit 1"
    reopened.close()


def test_kill_after_the_autosave_delay_loses_nothing(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    run_editor(tmp_path, wait_before_kill_s=AUTOSAVE_DELAY_s + 1)
    assert lock_state(path) is LockState.CRASHED
    assert ProjectSession().open(path).project.settings.name == "edit 2"
