"""DXF inspections as background jobs in a child process (spec 11 step 2a-2).

Parsing a large architectural DXF takes tens of seconds (22 s for 200 000 entities). In a
thread it starved autosave of the GIL (a 0.05 s save took 2.6 s), so the parse runs in a
spawned child process (founder): the engine stays responsive and a cancel kills the child,
even inside ezdxf's own file read (~94 % of the parse).

- One job at a time (founder): starting a new one cancels the running one.
- The child is killed on cancel, on a new inspect, when the project closes and when the
  engine shuts down (`cancel_all`); each kill waits until the process has gone.
- A child that dies without a result (crash, out of memory) ends the job as failed with
  the exit code; the monitor never waits on a dead child.
"""

import multiprocessing
import threading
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
POLL_s = 0.05  # how often the monitor looks at the pipe and the cancel flag
KILL_WAIT_s = 5.0  # terminate, then kill, each waited for this long

JobState = Literal["running", "done", "failed", "cancelled"]
JobPhase = Literal["starting", "reading", "processing"]
ChildTarget = Callable[[str, DxfUnits | None, Connection], None]


class _Receiver(Protocol):
    """The reading end of the pipe (Connection, or PipeConnection on Windows)."""

    def poll(self, timeout: float = ...) -> bool: ...
    def recv(self) -> object: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class JobStatus:
    id: str
    path: Path
    state: JobState
    phase: JobPhase | None  # None once finished
    entities: int  # processed so far
    inspection: Inspection | None = None  # done with a result
    needs_units: bool = False  # done, but the file does not say its units
    error: str | None = None  # failed


class UnknownJobError(LookupError):
    """No inspect job with this id in the open project."""


class _Job:
    def __init__(self, job_id: str, path: Path, units: DxfUnits | None) -> None:
        self.status = JobStatus(job_id, path, "running", "starting", 0)
        self.units = units
        self.cancel = threading.Event()
        self.process: SpawnProcess | None = None
        self.monitor: threading.Thread | None = None


class InspectJobs:
    def __init__(self, inspections: Inspections, target: ChildTarget = child_main) -> None:
        self._inspections = inspections
        self._target = target
        self._context: SpawnContext = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()
        self._count = 0

    def start(self, path: Path, units: DxfUnits | None) -> JobStatus:
        """Start inspecting `path` in a child process; any running job is cancelled."""
        with self._lock:
            running = [job for job in self._jobs.values() if job.status.state == "running"]
            self._count += 1
            job = _Job(f"J{self._count}", path, units)
            self._jobs[job.status.id] = job
            while len(self._jobs) > KEPT_JOBS:
                self._jobs.popitem(last=False)
        for old in running:
            self._stop(old)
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

    def cancel(self, job_id: str) -> JobStatus:
        """Kill the job's child (waiting until it has gone); a finished job is unchanged."""
        with self._lock:
            job = self._job(job_id)
        self._stop(job)
        return job.status

    def cancel_all(self) -> None:
        """Project closed or engine shutting down: kill every child and forget the jobs."""
        with self._lock:
            jobs = list(self._jobs.values())
            self._jobs.clear()
        for job in jobs:
            self._stop(job)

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

    def _stop(self, job: _Job) -> None:
        with self._lock:
            job.cancel.set()
            if job.status.state == "running":
                job.status = replace(job.status, state="cancelled", phase=None)
            process = job.process
        if process is not None:
            _kill(process)

    def _run(self, job: _Job) -> None:
        path, units = job.status.path, job.units
        cached, generation = self._inspections.cached(path, units)
        if cached is not None:
            self._finish(job, replace(job.status, state="done", phase=None, inspection=cached))
            return
        receiver, sender = self._context.Pipe(duplex=False)
        process = self._context.Process(
            target=self._target,
            args=(str(path), units, sender),
            name=f"engine-inspect-{job.status.id}",
            daemon=True,  # also killed if the engine exits without closing
        )
        with self._lock:
            if job.cancel.is_set():
                receiver.close()
                sender.close()
                return
            process.start()
            job.process = process
        sender.close()  # the child holds the only writing end now
        try:
            message = self._watch(job, process, receiver)
        finally:
            receiver.close()
            if not job.cancel.is_set():
                process.join(KILL_WAIT_s)  # done or died: let it exit on its own first
            _kill(process)
        self._finish(job, self._outcome(job, process, message, generation))

    def _watch(
        self, job: _Job, process: SpawnProcess, receiver: _Receiver
    ) -> tuple[object, ...] | None:
        """Forward progress until the result comes, the child dies or the job is cancelled."""
        while not job.cancel.is_set():
            try:
                if receiver.poll(POLL_s):
                    received = receiver.recv()
                    if not isinstance(received, tuple) or not received:
                        return None
                    message: tuple[object, ...] = received
                    if message[0] != "progress":
                        return message
                    phase = message[1]
                    if phase in ("reading", "processing"):
                        with self._lock:
                            job.status = replace(
                                job.status, phase=phase, entities=int(str(message[2]))
                            )
                elif not process.is_alive() and not receiver.poll(0):
                    return None
            except (EOFError, OSError):
                return None  # the child closed the pipe without a result: it died
        return None

    def _outcome(
        self,
        job: _Job,
        process: SpawnProcess,
        message: tuple[object, ...] | None,
        generation: int,
    ) -> JobStatus:
        done = replace(job.status, phase=None)
        if message is None:
            return replace(
                done,
                state="failed",
                error=(
                    f"{job.status.path.name} could not be read: the drawing reader stopped"
                    f" unexpectedly (exit code {process.exitcode}); the file may be damaged"
                    " or too large for the available memory"
                ),
            )
        kind = message[0]
        if kind == "done" and isinstance(message[1], ParsedDrawing):
            stored = self._inspections.store(job.status.path, job.units, message[1], generation)
            return replace(done, state="done", inspection=stored)
        if kind == "needs_units":
            return replace(done, state="done", needs_units=True)
        return replace(done, state="failed", error=str(message[1]))

    def _finish(self, job: _Job, status: JobStatus) -> None:
        with self._lock:
            if not job.cancel.is_set():
                job.status = status


def _kill(process: SpawnProcess) -> None:
    """Terminate, then kill if needed, and wait until the process has gone."""
    if process.is_alive():
        process.terminate()
        process.join(KILL_WAIT_s)
    if process.is_alive():
        process.kill()
    process.join(KILL_WAIT_s)
