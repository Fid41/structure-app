"""DXF inspections as background jobs in a child process (spec 11 steps 2a-2 and 2b).

Parsing a large architectural DXF takes tens of seconds (22 s for 200 000 entities). In a
thread it starved autosave of the GIL (a 0.05 s save took 2.6 s), so the parse runs in a
spawned child process (founder): the engine stays responsive and a cancel kills the child,
even inside ezdxf's own file read (~94 % of the parse).

The child reads the file once and then stays alive holding the drawing (founder, 2b), so
choosing the units of a file that does not say them, or changing them after a units
warning, only processes again (about a second) and never reads the file twice.

States: running (reading / processing) → needs_units (waiting for units) or done; failed;
cancelled; expired (waited for units too long). `can_change_units` is true while the child
holds the drawing.

- One job at a time (founder): starting a new one cancels or releases the others.
- The child is killed on cancel, release (after import, dialog closed), a new inspect,
  project close, engine shutdown (`cancel_all`) and after `IDLE_KILL_s` idle (founder:
  10 minutes); each kill waits until the process has gone.
- A child that dies without a result (crash, out of memory) ends the job as failed with
  the exit code; the monitor never waits on a dead child.
"""

import multiprocessing
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnContext, SpawnProcess
from pathlib import Path
from typing import Literal, Protocol

from engine.io.dxf_import import DxfUnits
from engine.io.underlay_child import child_main
from engine.io.underlay_inspect import Inspection, Inspections, ParsedDrawing

KEPT_JOBS = 10  # finished jobs remembered for status requests
POLL_s = 0.05  # how often the monitor looks at the pipe, the cancel flag and the idle time
KILL_WAIT_s = 5.0  # terminate, then kill, each waited for this long
IDLE_KILL_s = 600.0  # founder: a held drawing is released after 10 minutes unused

JobState = Literal["running", "needs_units", "done", "failed", "cancelled", "expired"]
JobPhase = Literal["starting", "reading", "processing"]
ChildTarget = Callable[[str, DxfUnits | None, Connection, Connection], None]
_WAITING: frozenset[JobState] = frozenset({"needs_units", "done"})
_LIVE: frozenset[JobState] = frozenset({"running", "needs_units"})  # the reader still works


@dataclass(frozen=True)
class JobStatus:
    id: str
    path: Path
    state: JobState
    phase: JobPhase | None  # while running
    entities: int  # processed so far
    inspection: Inspection | None = None  # done
    error: str | None = None  # failed / expired
    can_change_units: bool = False  # the child still holds the read drawing


class UnknownJobError(LookupError):
    """No inspect job with this id in the open project."""


class JobStateError(Exception):
    """The job cannot do that now (e.g. new units after its drawing was released)."""


class _Receiver(Protocol):
    """The reading end of the pipe (Connection, or PipeConnection on Windows)."""

    def poll(self, timeout: float = ...) -> bool: ...
    def recv(self) -> object: ...
    def close(self) -> None: ...


class _Sender(Protocol):
    def send(self, obj: object) -> None: ...
    def close(self) -> None: ...


class _Job:
    def __init__(self, job_id: str, path: Path, units: DxfUnits | None) -> None:
        self.status = JobStatus(job_id, path, "running", "starting", 0)
        self.units = units
        self.stop = threading.Event()  # kill the child (cancel, release, idle, close)
        self.cancelled = False  # a cancel (not a release): the outcome is "cancelled"
        self.process: SpawnProcess | None = None
        self.commands: _Sender | None = None
        self.monitor: threading.Thread | None = None
        self.idle_since: float | None = None


class InspectJobs:
    def __init__(
        self,
        inspections: Inspections,
        target: ChildTarget = child_main,
        idle_kill_s: float = IDLE_KILL_s,
    ) -> None:
        self._inspections = inspections
        self._target = target
        self._idle_kill_s = idle_kill_s
        self._context: SpawnContext = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()
        self._count = 0

    def start(self, path: Path, units: DxfUnits | None) -> JobStatus:
        """Start inspecting `path` in a child process; other jobs are cancelled or released."""
        with self._lock:
            others = list(self._jobs.values())
            self._count += 1
            job = _Job(f"J{self._count}", path, units)
            self._jobs[job.status.id] = job
            while len(self._jobs) > KEPT_JOBS:
                self._jobs.popitem(last=False)
        for old in others:
            self._end(old, cancel=old.status.state in ("running", "needs_units"))
        monitor = threading.Thread(
            target=self._run, args=(job,), name=f"inspect-{job.status.id}", daemon=True
        )
        job.monitor = monitor
        started = job.status  # as started: the monitor may move on at once
        monitor.start()
        return started

    def get(self, job_id: str) -> JobStatus:
        with self._lock:
            return self._job(job_id).status

    def set_units(self, job_id: str, units: DxfUnits) -> JobStatus:
        """Process the held drawing again in `units` (no second read of the file). A reader
        that died meanwhile fails the job with its exit code (returned, not raised)."""
        with self._lock:
            job = self._job(job_id)
            if job.status.state == "failed":
                return job.status  # the reader died: its exit code is in the error
            # compare and set: only a job waiting with its drawing held takes new units
            waiting = job.status.state in _WAITING and job.status.can_change_units
            if not waiting or job.commands is None:
                raise JobStateError(
                    f"{job.status.path.name} is no longer held in memory; inspect the file again"
                )
            process = job.process
            try:
                job.commands.send(("units", units))
            except (OSError, EOFError):
                sent = False
            else:
                sent = True
            if sent:
                job.units = units
                job.idle_since = None
                job.status = replace(
                    job.status, state="running", phase="processing", entities=0, error=None
                )
                return job.status
        assert process is not None  # commands exist only once the child started
        self._died(job, process)
        return job.status

    def cancel(self, job_id: str) -> JobStatus:
        """Stop the job: a running or waiting job is cancelled; a finished one keeps its
        result and only lets its drawing go. Waits until the child has gone."""
        with self._lock:
            job = self._job(job_id)
        self._end(job, cancel=job.status.state in ("running", "needs_units"))
        return job.status

    def release_all(self) -> None:
        """Let every held drawing go (after an import): the results stay."""
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            self._end(job, cancel=job.status.state in ("running", "needs_units"))

    def cancel_all(self) -> None:
        """Project closed or engine shutting down: kill every child and forget the jobs."""
        with self._lock:
            jobs = list(self._jobs.values())
            self._jobs.clear()
        for job in jobs:
            self._end(job, cancel=True)

    def join(self, job_id: str, timeout_s: float) -> JobStatus:
        """Wait for the job's monitor to end (tests)."""
        with self._lock:
            job = self._job(job_id)
        if job.monitor is not None:
            job.monitor.join(timeout_s)
        return job.status

    def child_pid(self, job_id: str) -> int | None:
        """Process id of the job's child, once started (tests)."""
        with self._lock:
            process = self._job(job_id).process
        return None if process is None else process.pid

    def _job(self, job_id: str) -> _Job:
        try:
            return self._jobs[job_id]
        except KeyError:
            raise UnknownJobError(f"no inspect job {job_id}") from None

    def _end(self, job: _Job, *, cancel: bool) -> None:
        with self._lock:
            job.stop.set()
            if cancel and job.status.state in ("running", "needs_units"):
                job.cancelled = True
                job.status = replace(
                    job.status, state="cancelled", phase=None, can_change_units=False
                )
            else:
                job.status = replace(job.status, can_change_units=False)
            process = job.process
        if process is not None:
            _kill(process)

    def _run(self, job: _Job) -> None:
        path, units = job.status.path, job.units
        cached, generation = self._inspections.cached(path, units)
        if cached is not None:
            self._update(job, lambda s: replace(s, state="done", phase=None, inspection=cached))
            return
        receiver, child_results = self._context.Pipe(duplex=False)
        child_commands, sender = self._context.Pipe(duplex=False)
        process = self._context.Process(
            target=self._target,
            args=(str(path), units, child_results, child_commands),
            name=f"engine-inspect-{job.status.id}",
            daemon=True,  # also killed if the engine exits without closing
        )
        with self._lock:
            if job.stop.is_set():
                for end in (receiver, child_results, child_commands, sender):
                    end.close()
                return
            process.start()
            job.process = process
            job.commands = sender
        child_results.close()  # the child holds the only writing end now
        child_commands.close()
        try:
            self._watch(job, process, receiver, generation)
        finally:
            receiver.close()
            sender.close()
            if not job.stop.is_set():
                process.join(KILL_WAIT_s)  # it ended by itself: let it exit first
            _kill(process)
            with self._lock:
                job.status = replace(job.status, can_change_units=False)

    def _watch(
        self, job: _Job, process: SpawnProcess, receiver: _Receiver, generation: int
    ) -> None:
        """Forward the child's messages until it dies or the job is stopped."""
        while not job.stop.is_set():
            if self._idle_too_long(job):
                self._expire(job)
                return
            try:
                if not receiver.poll(POLL_s):
                    if not process.is_alive() and not receiver.poll(0):
                        self._died(job, process)
                        return
                    continue
                received = receiver.recv()
            except (EOFError, OSError):
                self._died(job, process)  # the child closed the pipe without a result
                return
            if not isinstance(received, tuple) or not received:
                continue
            if not self._handle(job, received, generation):
                return

    def _handle(self, job: _Job, message: tuple[object, ...], generation: int) -> bool:
        """Apply one message; False when the child has finished for good. Each message only
        moves a running job on (a job cancelled, released or waiting is left alone), read
        and written under the lock (`_update`)."""
        kind = message[0]
        if kind == "progress":
            phase, entities = message[1], int(str(message[2]))
            if phase in ("reading", "processing"):
                self._update(
                    job,
                    lambda s: (
                        replace(s, phase=phase, entities=entities) if s.state == "running" else None
                    ),
                )
            return True
        if kind == "done" and isinstance(message[1], ParsedDrawing):
            stored = self._inspections.store(job.status.path, job.units, message[1], generation)
            self._update(job, lambda s: _held(s, "done", stored), idle=True)
            return True
        if kind == "needs_units":
            self._update(job, lambda s: _held(s, "needs_units", None), idle=True)
            return True
        error = str(message[1])
        self._update(
            job,
            lambda s: (
                replace(s, state="failed", phase=None, error=error, can_change_units=False)
                if s.state in _LIVE
                else None
            ),
        )
        return False

    def _idle_too_long(self, job: _Job) -> bool:
        with self._lock:
            since = job.idle_since
            waiting = job.status.state in _WAITING
        return waiting and since is not None and time.monotonic() - since > self._idle_kill_s

    def _expire(self, job: _Job) -> None:
        def expired(s: JobStatus) -> JobStatus:
            if s.state != "needs_units":
                return replace(s, can_change_units=False)
            error = f"{s.path.name} waited too long for its units; inspect the file again"
            return replace(s, state="expired", error=error, can_change_units=False)

        self._update(job, expired)

    def _died(self, job: _Job, process: SpawnProcess) -> None:
        """The reader ended. A finished job keeps its result (it only lets the drawing go);
        a job still running or waiting for units fails with the reader's exit code."""
        with self._lock:
            state = job.status.state
        if state not in _LIVE:  # finished (keeps its result) or failed already
            self._update(job, lambda s: replace(s, can_change_units=False))
            return
        process.join(KILL_WAIT_s)

        def died(s: JobStatus) -> JobStatus | None:
            if s.state not in _LIVE:
                return replace(s, can_change_units=False)
            error = (
                f"{s.path.name} could not be read: the drawing reader stopped unexpectedly"
                f" (exit code {process.exitcode}); the file may be damaged or too large for"
                " the available memory"
            )
            return replace(s, state="failed", phase=None, can_change_units=False, error=error)

        self._update(job, died)

    def _update(
        self, job: _Job, change: Callable[[JobStatus], JobStatus | None], idle: bool = False
    ) -> None:
        """The one way the monitor changes a job: `change` gets the current status and
        returns the new one (None: no change), read and written under the lock, so no update
        can overwrite another made in between (e.g. `set_units`). A cancelled job is left
        alone; `idle` starts its idle clock (waiting for units or holding a result)."""
        with self._lock:
            if job.cancelled:
                return
            new = change(job.status)
            if new is not None:
                job.status = new
                if idle:
                    job.idle_since = time.monotonic()


def _kill(process: SpawnProcess) -> None:
    """Terminate, then kill if needed, and wait until the process has gone."""
    if process.is_alive():
        process.terminate()
        process.join(KILL_WAIT_s)
    if process.is_alive():
        process.kill()
    process.join(KILL_WAIT_s)


def _held(status: JobStatus, state: JobState, inspection: Inspection | None) -> JobStatus | None:
    """A running job now waiting with its drawing held: for units (needs_units) or with its
    result (done); any other job unchanged (None)."""
    if status.state != "running":
        return None
    return replace(
        status, state=state, inspection=inspection, phase=None, error=None, can_change_units=True
    )
