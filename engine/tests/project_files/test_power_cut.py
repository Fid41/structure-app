"""The power-cut helper fails only the file under test (unit 3.6 flaky-test fix).

Reproduces the intermittent failure on purpose: another session's autosave fires while the
power cut is patched in. Before the fix its timer thread hit the patched write and pytest
failed the running test with an unhandled thread exception.
"""

import time
from pathlib import Path

import pytest

from engine.io.project_store import create_project, open_project, save_project
from engine.io.session import ProjectSession, SaveState
from engine.model.settings import ProjectSettings
from project_files.power_cut import power_cut_while_writing

# Timing-sensitive (timers, child processes, time bounds): run in the serial pass.
pytestmark = pytest.mark.timing

WAIT_s = 5.0


def test_other_sessions_save_normally_during_a_power_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    other = ProjectSession(autosave_delay_s=0.05, autosave_max_wait_s=0.05)
    other_path = tmp_path / "other.mtsd"
    other.create(other_path, ProjectSettings())
    target = tmp_path / "job.mtsd"
    old = create_project(target, ProjectSettings(name="Old"))
    power_cut_while_writing(monkeypatch, target)

    project = other.current().project
    renamed = project.settings.model_copy(update={"name": "Saved by autosave"})
    other.edit(project.model_copy(update={"settings": renamed}))
    deadline = time.monotonic() + WAIT_s
    while other.status().state is not SaveState.SAVED and time.monotonic() < deadline:
        time.sleep(0.01)
    assert other.status().state is SaveState.SAVED  # its write was not cut
    other.close()
    assert open_project(other_path).settings.name == "Saved by autosave"

    with pytest.raises(KeyboardInterrupt, match="power cut"):
        save_project(target, old.model_copy(update={"settings": ProjectSettings(name="New")}))
    monkeypatch.undo()
    assert open_project(target).settings.name == "Old"
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix != ".lock") == [
        "job.mtsd",
        "other.mtsd",
        "other.mtsd.backups",
    ]
