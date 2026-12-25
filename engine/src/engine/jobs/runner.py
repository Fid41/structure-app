"""Analysis jobs in a spawned child process (spec 17 step 2b-2).

A 15-storey takedown takes ~9 s; in a thread it would starve autosave and requests of the
GIL (measured with the DXF inspect, spec 11), so it runs in a child process that only
analyses (`analysis_child`). The monitor thread forwards progress and, on success, hands the
results to `on_done` (the session stores them). Cancel kills the child: an analysis is all
or nothing, so a cancelled job stores nothing.

- One job at a time; starting another while one runs is refused (`JobBusyError`).
- The child is killed on cancel, project close, engine shutdown (`cancel_all`).
- A child that dies without a result ends the job as failed with its exit code.
"""

import itertools
import multiprocessing
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnContext, SpawnProcess
from typing import Literal

from engine.io.traces import StoredTrace
from engine.jobs import pipes
from engine.jobs.analysis_child import child_main
from engine.jobs.notes_child import child_main as notes_main
from engine.model.project import ElementResult

JobKind = Literal["analyse", "design", "rerun_stale", "notes"]
JobState = Literal["running", "done", "failed", "cancelled"]
POLL_s = 0.05
KILL_WAIT_s = 5.0
KEPT_JOBS = 10
PDF_KEEP_s = 30 * 60.0  # a built book waits this long to be downloaded (founder)


class JobBusyError(RuntimeError):
    """A job is already running."""


@dataclass(frozen=True)
class JobStatus:
    id: str
    kind: JobKind
    state: JobState
    done: int = 0
    total: int = 1
    message: str = "Starting"
    error: str | None = None
    written: int = 0  # results stored when done


@dataclass(frozen=True)
class JobOutput:
    job: JobStatus
    results: tuple[ElementResult, ...]
    traces: Mapping[str, StoredTrace]
    only: frozenset[str] | None  # re-run: write only these


Target = Callable[[str, Connection, bool], None]  # project JSON, pipe, design beams
OnDone = Callable[[JobOutput], int]  # returns how many results were written


@dataclass
class _Job:
    status: JobStatus
    process: SpawnProcess
    monitor: threading.Thread
    only: frozenset[str] | None
    warnings: int = 0
    cancelled: bool = False
    design: bool = False
    revision: int | None = None  # notes: the model revision the book was built from
    pdf: bytes | None = None  # notes: the book, until downloaded or freed
    timer: threading.Timer | None = None


@dataclass(frozen=True)
class Book:
    pdf: bytes
    revision: int | None


class AnalysisJobs:
    def __init__(
        self,
        on_done: OnDone,
        target: Target = child_main,
        notes_target: Callable[..., None] = notes_main,
    ) -> None:
        self._on_done = on_done
        self._target = target
        self._notes_target = notes_target
        self._context: SpawnContext = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._jobs: dict[str, _Job] = {}
        self._ids = itertools.count(1)

    def start(
        self,
        kind: JobKind,
        project_json: str,
        only: frozenset[str] | None,
        warnings: int = 0,
        design: bool = False,
    ) -> JobStatus:
        """`warnings`: the model check's warnings at the start, for the summary line;
        `design`: the child also designs the beams (spec 18)."""
        args = (project_json, None, design)  # the pipe goes in the middle
        return self._launch(kind, self._target, args, only, warnings, design)

    def start_notes(
        self, project_json: str, traces: Mapping[str, StoredTrace], order: object, revision: int
    ) -> JobStatus:
        """The Structural Notes (spec 24 step 24a-2): the book is held on the job."""
        args = (project_json, traces, order, None)  # the pipe goes last
        return self._launch("notes", self._notes_target, args, None, revision=revision)

    def _launch(
        self,
        kind: JobKind,
        target: Callable[..., None],
        args: tuple[object, ...],
        only: frozenset[str] | None,
        warnings: int = 0,
        design: bool = False,
        revision: int | None = None,
    ) -> JobStatus:
        with self._lock:
            if any(j.status.state == "running" for j in self._jobs.values()):
                raise JobBusyError("a job is already running; wait for it or cancel it")
            self._free_books()  # a new job frees any book still held
            job_id = f"J{next(self._ids)}"
            receive, send = self._context.Pipe(duplex=False)
            filled = tuple(send if a is None else a for a in args)
            process = self._context.Process(target=target, args=filled, daemon=True)
            process.start()
            send.close()  # the child holds its end
            status = JobStatus(job_id, kind, "running")
            monitor = threading.Thread(
                target=self._monitor, args=(job_id, receive), daemon=True, name=job_id
            )
            job = _Job(status, process, monitor, only, warnings, design=design, revision=revision)
            self._jobs[job_id] = job
            self._forget_old()
        monitor.start()
        return status

    def take_book(self, job_id: str) -> Book | None:
        """The finished book, freed as it is handed over (one download per build)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.pdf is None:
                return None
            book = Book(job.pdf, job.revision)
            self._free(job)
            return book

    def has_book(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            return job is not None and job.pdf is not None

    def free_books(self) -> None:
        with self._lock:
            self._free_books()

    def _free_books(self) -> None:
        for job in self._jobs.values():
            self._free(job)

    def _free(self, job: _Job) -> None:
        job.pdf = None
        if job.timer is not None:
            job.timer.cancel()
            job.timer = None

    def _expire(self, job: _Job) -> None:
        with self._lock:
            self._free(job)

    def status(self, job_id: str) -> JobStatus | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return None if job is None else job.status

    def cancel(self, job_id: str) -> JobStatus | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.status.state == "running":
                job.cancelled = True
                job.status = replace(job.status, state="cancelled", message="Cancelled")
            process = job.process
        _kill(process)
        return self.status(job_id)

    def cancel_all(self) -> None:
        with self._lock:
            running = [j for j in self._jobs.values() if j.status.state == "running"]
            self._free_books()  # the project closed: its book goes too
        for job in running:
            self.cancel(job.status.id)

    def join(self, job_id: str, timeout_s: float) -> JobStatus | None:
        """Wait for the monitor to finish (tests and shutdown)."""
        with self._lock:
            job = self._jobs.get(job_id)
        if job is not None:
            job.monitor.join(timeout_s)
        return self.status(job_id)

    def _monitor(self, job_id: str, receive: Connection) -> None:
        job = self._jobs[job_id]
        outcome: tuple[object, ...] | None = None
        while outcome is None:
            if job.cancelled:
                break
            received = pipes.receive(receive, POLL_s, job.process.is_alive)
            if received is pipes.EMPTY:
                continue
            if not isinstance(received, pipes.Message):
                break
            message: tuple[object, ...] = received.value  # type: ignore[assignment]
            if message[0] == "progress":
                self._update(job, done=message[1], total=message[2], message=message[3])
            else:
                outcome = message
        receive.close()
        job.process.join(KILL_WAIT_s)
        if job.cancelled:
            return
        if outcome is None:
            code = job.process.exitcode
            self._update(
                job,
                state="failed",
                error=f"the analysis stopped unexpectedly (exit code {code})",
            )
        elif outcome[0] == "failed":
            self._update(job, state="failed", error=str(outcome[1]))
        elif outcome[0] == "pdf":
            with self._lock:
                job.pdf = outcome[1]  # type: ignore[assignment]
                job.timer = threading.Timer(PDF_KEEP_s, self._expire, args=(job,))
                job.timer.daemon = True
                job.timer.start()
            self._update(job, state="done", done=job.status.total, message="The book is ready")
        else:
            results = tuple(ElementResult.model_validate_json(r) for r in outcome[1])  # type: ignore[attr-defined]
            traces: Mapping[str, StoredTrace] = outcome[2]  # type: ignore[assignment]
            try:
                written = self._on_done(JobOutput(job.status, results, traces, job.only))
            except Exception as error:  # the project closed or changed meanwhile
                self._update(job, state="failed", error=f"results not stored: {error}")
                return
            self._update(
                job,
                state="done",
                done=job.status.total,
                message=summary(written, job.warnings, job.design, design_warnings(results)),
                written=written,
            )

    def _update(self, job: _Job, **changes: object) -> None:
        with self._lock:
            if job.status.state == "running":
                job.status = replace(job.status, **changes)  # type: ignore[arg-type]

    def _forget_old(self) -> None:
        finished = [k for k, j in self._jobs.items() if j.status.state != "running"]
        for k in finished[: max(0, len(self._jobs) - KEPT_JOBS)]:
            del self._jobs[k]


def summary(written: int, warnings: int, design: bool = False, design_warnings: int = 0) -> str:
    """ "Analysed 412 elements · 3 warnings" (spec 17 step 2c); "Designed …" with
    " · 1 design warning" (spec 18)."""
    verb = "Designed" if design else "Analysed"
    text = f"{verb} {written} element{'' if written == 1 else 's'}"
    if warnings:
        text += f" · {warnings} warning{'' if warnings == 1 else 's'}"
    if design_warnings:
        text += f" · {design_warnings} design warning{'' if design_warnings == 1 else 's'}"
    return text


def design_warnings(results: tuple[ElementResult, ...]) -> int:
    """Distinct design warnings (one shared by two beams counts once)."""
    found: set[str] = set()
    for r in results:
        design = r.data.get("design")
        warnings = design.get("warnings") if isinstance(design, dict) else None
        if isinstance(warnings, list):
            found |= {str(w) for w in warnings}
    return len(found)


def _kill(process: SpawnProcess) -> None:
    """Terminate, then kill if needed, and wait until the process has gone."""
    if process.is_alive():
        process.terminate()
        process.join(KILL_WAIT_s)
    if process.is_alive():
        process.kill()
    process.join(KILL_WAIT_s)
