"""Fixes of a failing column, worked out when its calc is opened (spec 20 step 2c).

The fixes need the takedown. Small models build it in the request (cheap; never on the
session lock); large ones in a held child process (`fixes_child`) that keeps the takedown of
one model revision and answers column after column, so the engine process never spends
seconds of GIL on it (founder, after the DXF parse). Until the child answers the column reads
"working" and the UI asks again.

Answers are cached by (column id, input hash): a column keeps its fixes until it goes out of
date. The child is let go when the revision changes, after IDLE_KILL_s without orders, and
on project close and engine shutdown (`stop`).
"""

import contextlib
import multiprocessing
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnProcess
from typing import Literal, Protocol

from pydantic import JsonValue

from engine.analysis.takedown import Takedown, takedown
from engine.codes import get_code
from engine.design.column_designer import column_fixes
from engine.jobs.fixes_child import child_main, fixes_json
from engine.jobs.runner import POLL_s, _kill
from engine.model.project import Project

# Engine choices, not engineering values: a takedown of up to ~300 elements takes well under
# 1 s (4 storeys, 82 elements: 0.23 s; 15 storeys, 2584: ~9 s), so it is built in the request.
INLINE_MAX_ELEMENTS = 300
IDLE_KILL_s = 600.0
EXIT_WAIT_s = 5.0  # how long a worker that closed its pipe may take to exit

FixesState = Literal["ready", "working", "failed"]
Key = tuple[str, str]  # column id, input hash
Target = Callable[[str, Connection, Connection], None]


class _Sender(Protocol):
    """The writing end of a pipe (Connection, or PipeConnection on Windows)."""

    def send(self, obj: object) -> None: ...


@dataclass(frozen=True)
class FixesAnswer:
    state: FixesState
    fixes: tuple[JsonValue, ...] = ()
    error: str | None = None


@dataclass
class _Worker:
    revision: int
    process: SpawnProcess
    orders: _Sender
    pending: dict[str, Key] = field(default_factory=dict)  # column id → key
    last_order_at: float = field(default_factory=time.monotonic)
    stopped: bool = False


class ColumnFixes:
    def __init__(
        self, target: Target = child_main, inline_max_elements: int = INLINE_MAX_ELEMENTS
    ) -> None:
        self._target = target
        self._inline_max = inline_max_elements
        self._context = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._cache: dict[Key, FixesAnswer] = {}
        self._worker: _Worker | None = None
        self._inline: tuple[int, Takedown] | None = None

    def get(self, revision: int, key: Key, project: Project) -> FixesAnswer:
        """The fixes of column `key[0]` at model `revision` (project = that revision)."""
        with self._lock:
            known = self._cache.get(key)
            if known is not None:
                return known
            if len(project.elements) > self._inline_max:
                self._ask_child(revision, key, project)
                return FixesAnswer("working")
            cached = self._inline if self._inline and self._inline[0] == revision else None
        code = get_code(project.settings.code, project.settings.code_settings())
        result = cached[1] if cached else takedown(project, code)
        try:
            found = column_fixes(project, code, result, key[0])
            answer = FixesAnswer("ready", tuple(fixes_json(found)))
        except Exception as error:
            answer = FixesAnswer("failed", error=f"{type(error).__name__}: {error}")
        with self._lock:
            self._inline = (revision, result)
            self._cache[key] = answer
        return answer

    def stop(self) -> None:
        """Let the child go and forget every answer (project closed or opened, shutdown)."""
        with self._lock:
            worker, self._worker = self._worker, None
            self._cache.clear()
            self._inline = None
        if worker is not None:
            self._end(worker)

    def child_pid(self) -> int | None:
        """The running child's pid (tests)."""
        with self._lock:
            return None if self._worker is None else self._worker.process.pid

    def _ask_child(self, revision: int, key: Key, project: Project) -> None:
        worker = self._worker
        if worker is None or worker.revision != revision or not worker.process.is_alive():
            if worker is not None:
                threading.Thread(target=self._end, args=(worker,), daemon=True).start()
            worker = self._start(revision, project)
        worker.pending[key[0]] = key
        worker.last_order_at = time.monotonic()
        self._cache[key] = FixesAnswer("working")
        # A child that already ended: the monitor fails the column with its exit code.
        with contextlib.suppress(OSError):
            worker.orders.send(("fixes", key[0]))

    def _start(self, revision: int, project: Project) -> _Worker:
        receive, send = self._context.Pipe(duplex=False)
        orders_in, orders_out = self._context.Pipe(duplex=False)
        process = self._context.Process(
            target=self._target, args=(project.model_dump_json(), send, orders_in), daemon=True
        )
        process.start()
        send.close()
        orders_in.close()
        worker = _Worker(revision, process, orders_out)
        self._worker = worker
        threading.Thread(target=self._monitor, args=(worker, receive), daemon=True).start()
        return worker

    def _monitor(self, worker: _Worker, receive: Connection) -> None:
        while not worker.stopped:
            try:
                ready = receive.poll(POLL_s)
            except OSError:  # the child's end of the pipe is gone (Windows: broken pipe)
                break
            if ready:
                try:
                    message = receive.recv()
                except (EOFError, OSError):
                    break
                self._answer(worker, message)
            elif not worker.process.is_alive():
                try:
                    if receive.poll(0):  # a last answer sent just before it ended
                        continue
                except OSError:  # Windows: the pipe has ended with the child
                    pass
                break
            elif self._idle(worker):
                break
        receive.close()
        if not worker.stopped:
            # The pipe can close before the process has exited: wait for it, so its exit
            # code is known (a crash reads "exit code 3", not "None").
            worker.process.join(EXIT_WAIT_s)
        code = worker.process.exitcode
        self._fail_pending(worker, f"the fixes worker stopped (exit code {code})")
        self._end(worker)

    def _answer(self, worker: _Worker, message: tuple[object, ...]) -> None:
        with self._lock:
            if message[0] == "fixes":
                key = worker.pending.pop(str(message[1]), None)
                if key is not None:
                    fixes = message[2]
                    assert isinstance(fixes, list)
                    self._cache[key] = FixesAnswer("ready", tuple(fixes))
            elif message[0] == "failed":
                column = message[1]
                columns = list(worker.pending) if column is None else [str(column)]
                for c in columns:
                    key = worker.pending.pop(c, None)
                    if key is not None:
                        self._cache[key] = FixesAnswer("failed", error=str(message[2]))

    def _idle(self, worker: _Worker) -> bool:
        with self._lock:
            quiet = time.monotonic() - worker.last_order_at
            return not worker.pending and quiet > IDLE_KILL_s

    def _fail_pending(self, worker: _Worker, error: str) -> None:
        """A crash fails the columns it was working on; a stop (new revision, close) only
        forgets them, so the next ask starts again. A column already asked of a newer child
        is left to it."""
        with self._lock:
            newer = self._worker if self._worker is not worker else None
            asked = set() if newer is None else set(newer.pending.values())
            for key in worker.pending.values():
                if key in asked:
                    continue
                if worker.stopped:
                    self._cache.pop(key, None)
                else:
                    self._cache[key] = FixesAnswer("failed", error=error)
            worker.pending.clear()
            if self._worker is worker:
                self._worker = None

    def _end(self, worker: _Worker) -> None:
        worker.stopped = True
        with contextlib.suppress(OSError, ValueError):
            worker.orders.send(("stop",))
        _kill(worker.process)
