"""DXF inspections as jobs in a spawned child process (spec 11 step 2a-2).

The parse never runs in the engine process: autosave stays under 1 s while a real parse
runs (founder), the child is killed on cancel, a new inspect, project close (and engine
shutdown, in tests/api) with no process left behind, a crashing child ends the job as
failed, and the child imports nothing that can reach the session or the project.
"""

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from ezdxf.filemanagement import new as new_drawing

from engine.io import underlay_child, underlay_inspect
from engine.io.dxf_import import open_dxf
from engine.io.lock import pid_running
from engine.io.session import ProjectSession, SaveState
from engine.io.underlay_inspect import Inspections, UnknownInspectionError
from engine.io.underlay_jobs import (
    ChildTarget,
    InspectJobs,
    JobStateError,
    JobStatus,
    UnknownJobError,
)
from engine.model.settings import ProjectSettings
from jobs.broken_pipe import break_pipes_of

from .test_underlay_files import big_drawing, open_with_underlay
from .underlay_children import (
    counting_child,
    crashing_child,
    held_child,
    reads_of,
    release_file,
    silent_child,
    units_then_progress_child,
)

# Timing-sensitive (timers, child processes, time bounds): run in the serial pass.
pytestmark = pytest.mark.timing

NOW = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)
AUTOSAVE_BUDGET_s = 1.0  # founder (spec 11 step 2)
WAIT_s = 30.0  # spawning a child takes about half a second
ENGINE_SRC = Path(__file__).resolve().parents[2] / "src"


def dxf_file(folder: Path, name: str = "plan.dxf", lines: int = 1) -> Path:
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for i in range(lines):
        msp.add_line((i % 600 * 100, i // 600 * 100), (i % 600 * 100 + 80, i // 600 * 100))
    path = folder / name
    doc.saveas(path)
    return path


def wait_for(condition: Callable[[], bool], timeout_s: float = WAIT_s) -> None:
    end = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def finished(jobs: InspectJobs, job_id: str) -> JobStatus:
    """Wait until the job is no longer running (its child may stay alive, holding the
    drawing for a units change)."""
    wait_for(lambda: jobs.get(job_id).state != "running")
    return jobs.get(job_id)


def reading(jobs: InspectJobs, job_id: str) -> int:
    """Wait until the child runs and reports "reading"; its process id."""
    wait_for(lambda: jobs.get(job_id).phase == "reading")
    pid = jobs.child_pid(job_id)
    assert pid is not None and pid_running(pid)
    return pid


def open_session(
    path: Path, delay_s: float = 3600, target: ChildTarget | None = None
) -> ProjectSession:
    session = ProjectSession(
        clock=lambda: NOW, autosave_delay_s=delay_s, autosave_max_wait_s=delay_s
    )
    if target is not None:
        session.inspect_jobs = InspectJobs(session.inspections, target=target)
    session.create(path, ProjectSettings())
    return session


# --- the engine keeps working while a parse runs ----------------------------------------


def test_autosave_completes_while_an_inspect_is_held(tmp_path: Path) -> None:
    session = open_session(tmp_path / "job.mtsd", delay_s=0.05, target=held_child)
    dxf = dxf_file(tmp_path)
    job = session.inspect_jobs.start(dxf, None)
    reading(session.inspect_jobs, job.id)
    project = session.current().project
    renamed = project.settings.model_copy(update={"name": "Edited"})
    session.edit(project.model_copy(update={"settings": renamed}))
    wait_for(lambda: session.status().state is SaveState.SAVED)
    assert session.inspect_jobs.get(job.id).state == "running"  # saved while the parse runs
    release_file(dxf).touch()
    assert finished(session.inspect_jobs, job.id).state == "done"
    session.close()


def test_autosave_stays_under_1_s_while_a_real_parse_runs(tmp_path: Path) -> None:
    """A real 40 000-line DXF parses for ~4 s in the child while the session autosaves a
    200 000-entity underlay: a save must stay under 1 s (founder). In a thread it took
    2.6 s (GIL); in the child process it is not slowed."""
    session, _ = open_with_underlay(tmp_path / "job.mtsd", big_drawing())
    jobs = session.inspect_jobs
    job = jobs.start(dxf_file(tmp_path, lines=40_000), None)
    reading(jobs, job.id)
    times_s = []
    for _ in range(3):
        assert jobs.get(job.id).state == "running", "the parse must still run during the save"
        project = session.current().project
        session.edit(project.model_copy(update={"settings": project.settings}))
        start = time.perf_counter()
        session.save()
        times_s.append(time.perf_counter() - start)
    still_running = jobs.get(job.id).state == "running"
    print(f"\nsaves during the parse: {[round(t, 3) for t in times_s]} s")
    session.close()
    assert still_running, "the parse ended before the saves did: use a larger file"
    assert max(times_s) < AUTOSAVE_BUDGET_s, times_s


# --- the child is killed, never left behind -----------------------------------------------


def test_cancel_kills_the_child(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections(), target=held_child)
    job = jobs.start(dxf_file(tmp_path), None)
    pid = reading(jobs, job.id)
    cancelled = jobs.cancel(job.id)
    assert (cancelled.state, cancelled.phase) == ("cancelled", None)
    assert not pid_running(pid)
    assert finished(jobs, job.id).state == "cancelled"


def test_cancel_stops_a_real_parse_inside_ezdxfs_file_read(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections())
    job = jobs.start(dxf_file(tmp_path, lines=40_000), None)
    pid = reading(jobs, job.id)
    start = time.perf_counter()
    jobs.cancel(job.id)
    assert time.perf_counter() - start < 2.0  # the read takes ~4 s: it was interrupted
    assert not pid_running(pid)
    status = finished(jobs, job.id)
    assert status.state == "cancelled" and status.inspection is None


def test_a_new_inspect_kills_the_running_child(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections(), target=held_child)
    first = jobs.start(dxf_file(tmp_path, "a.dxf"), None)
    pid = reading(jobs, first.id)
    second = jobs.start(dxf_file(tmp_path, "b.dxf"), None)
    assert jobs.get(first.id).state == "cancelled"
    assert not pid_running(pid)
    reading(jobs, second.id)
    release_file(tmp_path / "b.dxf").touch()
    assert finished(jobs, second.id).state == "done"


def test_closing_the_project_kills_the_child(tmp_path: Path) -> None:
    session = open_session(tmp_path / "job.mtsd", target=held_child)
    job = session.inspect_jobs.start(dxf_file(tmp_path), None)
    pid = reading(session.inspect_jobs, job.id)
    session.close()
    assert not pid_running(pid)
    with pytest.raises(UnknownJobError):
        session.inspect_jobs.get(job.id)


def test_a_finished_child_holds_the_drawing_until_released(tmp_path: Path) -> None:
    """Founder (2b): the child stays alive after "done" so the units can change; letting
    it go (after an import, or the dialog closed) ends it and keeps the result."""
    jobs = InspectJobs(Inspections())
    job = jobs.start(dxf_file(tmp_path), None)
    done = finished(jobs, job.id)
    assert done.state == "done" and done.can_change_units
    pid = jobs.child_pid(job.id)
    assert pid is not None and pid_running(pid)
    released = jobs.cancel(job.id)
    assert (released.state, released.can_change_units) == ("done", False)
    assert released.inspection == done.inspection
    assert not pid_running(pid)
    jobs.start(dxf_file(tmp_path, "b.dxf"), None)  # a new job releases the old one too
    assert jobs.get(job.id).state == "done"


def test_release_all_after_an_import(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections())
    job = jobs.start(dxf_file(tmp_path), None)
    finished(jobs, job.id)
    pid = jobs.child_pid(job.id)
    jobs.release_all()
    assert pid is not None and not pid_running(pid)
    assert not jobs.get(job.id).can_change_units


def test_choosing_units_does_not_read_the_file_again(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections(), target=counting_child)
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_line((0, 0), (12, 9))
    path = tmp_path / "nounits.dxf"
    doc.saveas(path)
    job = jobs.start(path, None)
    asked = finished(jobs, job.id)
    assert (asked.state, asked.inspection, asked.can_change_units) == ("needs_units", None, True)
    running = jobs.set_units(job.id, "m")
    assert (running.state, running.phase) == ("running", "processing")
    in_m = finished(jobs, job.id)
    assert in_m.state == "done" and in_m.inspection is not None
    assert in_m.inspection.drawing.units == "m"
    assert in_m.inspection.drawing.extent is not None
    assert in_m.inspection.drawing.extent.max == (12000, 9000)
    assert in_m.inspection.drawing.units_warning is None
    jobs.set_units(job.id, "mm")  # a change after a units warning: processed again
    in_mm = finished(jobs, job.id)
    assert in_mm.inspection is not None and in_mm.inspection.id != in_m.inspection.id
    assert in_mm.inspection.drawing.units_warning is not None  # 12 mm wide
    assert reads_of(path) == 1  # one ezdxf read for all three
    jobs.cancel(job.id)


def test_units_after_the_drawing_was_released_are_refused(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections())
    job = jobs.start(dxf_file(tmp_path), None)
    finished(jobs, job.id)
    jobs.cancel(job.id)
    with pytest.raises(JobStateError, match=r"plan\.dxf is no longer held in memory"):
        jobs.set_units(job.id, "m")


def test_an_idle_held_drawing_is_let_go(tmp_path: Path) -> None:
    """Founder: 10 minutes unused (shortened here); done keeps its result, a file still
    waiting for units expires."""
    jobs = InspectJobs(Inspections(), idle_kill_s=0.3)
    done_job = jobs.start(dxf_file(tmp_path), None)
    finished(jobs, done_job.id)
    pid = jobs.child_pid(done_job.id)
    wait_for(lambda: not jobs.get(done_job.id).can_change_units)
    assert jobs.get(done_job.id).state == "done" and jobs.get(done_job.id).inspection
    wait_for(lambda: pid is not None and not pid_running(pid))
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_line((0, 0), (12, 9))
    doc.saveas(tmp_path / "nounits.dxf")
    waiting = jobs.start(tmp_path / "nounits.dxf", None)
    wait_for(lambda: jobs.get(waiting.id).state == "expired")
    assert jobs.get(waiting.id).error == (
        "nounits.dxf waited too long for its units; inspect the file again"
    )
    with pytest.raises(JobStateError):
        jobs.set_units(waiting.id, "m")


def test_large_memory_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Founder: above 1.5 GB in memory the drawing still imports, with a warning."""
    monkeypatch.setattr(underlay_inspect, "LARGE_MEMORY_bytes", 1)
    parsed = underlay_inspect.parse_opened(
        open_dxf(dxf_file(tmp_path)), "mm", "a" * 64, None, lambda: 2_345_000_000
    )
    assert parsed.memory_bytes == 2_345_000_000
    assert parsed.warnings[-1] == (
        "This drawing is large (2.3 GB in memory): purge unneeded layers/blocks in AutoCAD"
        " for a faster import."
    )


# --- failures never hang ------------------------------------------------------------------


@pytest.mark.parametrize(("target", "code"), [(crashing_child, 3), (silent_child, 0)])
def test_a_child_that_dies_without_a_result_fails_the_job(
    tmp_path: Path, target: ChildTarget, code: int
) -> None:
    jobs = InspectJobs(Inspections(), target=target)
    status = finished(jobs, jobs.start(dxf_file(tmp_path), None).id)
    assert status.state == "failed"
    assert status.error == (
        "plan.dxf could not be read: the drawing reader stopped unexpectedly"
        f" (exit code {code}); the file may be damaged or too large for the available memory"
    )


class _Sent:
    def __init__(self) -> None:
        self.messages: list[object] = []

    def send(self, message: object) -> None:
        self.messages.append(message)

    def close(self) -> None:
        return None


def test_the_child_reports_running_out_of_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_memory(*args: object) -> object:
        raise MemoryError

    monkeypatch.setattr(underlay_child, "open_dxf", no_memory)
    sent = _Sent()
    underlay_child.child_main(str(tmp_path / "big.dxf"), None, sent, _Sent())  # type: ignore[arg-type]
    assert sent.messages == [
        (
            "failed",
            "big.dxf could not be read: the drawing reader ran out of memory; purge unneeded"
            " layers or blocks in the DXF and try again",
        )
    ]


def test_parse_errors_and_missing_units_come_back_from_the_child(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections())
    text = tmp_path / "notes.dxf"
    text.write_text("Shopping list\nmilk\n", encoding="utf-8")
    failed = finished(jobs, jobs.start(text, None).id)
    assert failed.state == "failed" and failed.error is not None
    assert failed.error.startswith("notes.dxf is not a readable DXF file")
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_line((0, 0), (12000, 0))
    doc.saveas(tmp_path / "nounits.dxf")
    asked = finished(jobs, jobs.start(tmp_path / "nounits.dxf", None).id)
    assert (asked.state, asked.inspection, asked.can_change_units) == ("needs_units", None, True)
    jobs.cancel(asked.id)


def test_a_child_killed_while_waiting_for_units_fails_with_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Killed just before the units order is sent (a broken pipe on Windows): the job ends
    failed with the reader's exit code; choosing units then neither raises nor hangs."""
    jobs = InspectJobs(Inspections())
    break_pipes_of(monkeypatch, jobs)
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_line((0, 0), (12000, 0))
    doc.saveas(tmp_path / "nounits.dxf")
    asked = finished(jobs, jobs.start(tmp_path / "nounits.dxf", None).id)
    assert asked.state == "needs_units"
    process = jobs._job(asked.id).process
    assert process is not None
    process.kill()
    process.join(WAIT_s)
    status = jobs.set_units(asked.id, "mm")
    expected = (
        f"nounits.dxf could not be read: the drawing reader stopped unexpectedly (exit code"
        f" {process.exitcode}); the file may be damaged or too large for the available memory"
    )
    assert (status.state, status.error, status.can_change_units) == ("failed", expected, False)
    wait_for(lambda: jobs.get(asked.id).state == "failed")
    assert jobs.get(asked.id).error == expected
    jobs.cancel_all()


# --- results ----------------------------------------------------------------------------


def test_result_summary_and_cache(tmp_path: Path) -> None:
    inspections = Inspections()
    jobs = InspectJobs(inspections)
    dxf = dxf_file(tmp_path, lines=3)
    done = finished(jobs, jobs.start(dxf, None).id)
    assert done.state == "done" and done.inspection is not None
    assert done.inspection.drawing.entity_count == 3
    assert done.inspection.drawing.polylines == ()  # the geometry travels compressed
    assert inspections.get(done.inspection.id) == done.inspection
    again = finished(jobs, jobs.start(dxf, None).id)
    assert again.inspection == done.inspection and jobs.child_pid(again.id) is None  # cached


def test_a_result_after_the_project_changed_is_not_held(tmp_path: Path) -> None:
    inspections = Inspections()
    jobs = InspectJobs(inspections, target=held_child)
    dxf = dxf_file(tmp_path)
    job = jobs.start(dxf, None)
    reading(jobs, job.id)
    inspections.clear()  # another project opened
    release_file(dxf).touch()
    status = finished(jobs, job.id)
    assert status.state == "done" and status.inspection is not None
    with pytest.raises(UnknownInspectionError):
        inspections.get(status.inspection.id)


def test_unknown_jobs_and_cancelling_a_finished_job(tmp_path: Path) -> None:
    jobs = InspectJobs(Inspections())
    with pytest.raises(UnknownJobError, match="no inspect job J9"):
        jobs.get("J9")
    with pytest.raises(UnknownJobError):
        jobs.cancel("J9")
    done = finished(jobs, jobs.start(dxf_file(tmp_path), None).id)
    released = jobs.cancel(done.id)
    assert released == replace(done, can_change_units=False)  # result kept


def test_the_child_only_parses() -> None:
    """The child's module imports nothing that reaches the session, project or API."""
    code = (
        "import sys; import engine.io.underlay_child; "
        "print(','.join(sorted(m for m in sys.modules if m.startswith('engine'))))"
    )
    env = {**os.environ, "PYTHONPATH": str(ENGINE_SRC)}
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True
    ).stdout.strip()
    modules = set(out.split(","))
    assert "engine.io.underlay_child" in modules
    for forbidden in ("engine.io.session", "engine.io.project_store", "engine.model", "engine.api"):
        assert not any(m == forbidden or m.startswith(forbidden + ".") for m in modules), out


class _SlowSender:
    """The units order goes to the child; the send then waits (inside `set_units`, which
    holds the lock) until the monitor has the child's first progress message, and a moment
    more, so the two status updates collide every time."""

    def __init__(self, real: Any, seen: threading.Event) -> None:
        self.real, self.seen = real, seen

    def send(self, obj: object) -> None:
        self.real.send(obj)
        self.seen.wait(5.0)
        time.sleep(0.2)  # the monitor builds its update now, while set_units holds the lock

    def close(self) -> None:
        self.real.close()


def test_progress_after_units_never_brings_the_prompt_back() -> None:
    # The race seen in a full run: the child got the units and reported progress before
    # set_units had written "running"; the monitor built its update from the old
    # "needs_units" status without the lock and wrote it back after set_units, so the
    # user would see the units prompt return.
    seen = threading.Event()

    class Spy(InspectJobs):
        def _handle(self, job: Any, message: tuple[object, ...], generation: int) -> bool:
            if message[0] == "progress":
                seen.set()
            return super()._handle(job, message, generation)

    jobs = Spy(Inspections(), target=units_then_progress_child)
    status = jobs.start(Path("nounits.dxf"), None)
    assert finished(jobs, status.id).state == "needs_units"
    held = jobs._jobs[status.id]  # the test slows this job's units order
    held.commands = _SlowSender(held.commands, seen)
    assert jobs.set_units(status.id, "m").state == "running"
    wait_for(lambda: jobs.get(status.id).entities == 7)  # the progress message applied
    after = jobs.get(status.id)
    assert (after.state, after.phase) == ("running", "processing")
    jobs.cancel(status.id)
