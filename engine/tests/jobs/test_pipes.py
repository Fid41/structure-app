"""The one helper reading a child's pipe in the parent (`engine.jobs.pipes`), and a scan
that keeps every background worker on it."""

import ast
from pathlib import Path

from engine.jobs import pipes

ENGINE = Path(__file__).resolve().parents[2] / "src" / "engine"
# The parent side of every background worker: analysis/design jobs and column fixes in
# jobs/, DXF inspect in io/underlay_jobs.py.
WORKER_MODULES = [*sorted(ENGINE.glob("jobs/*.py")), ENGINE / "io" / "underlay_jobs.py"]
HELPER = ENGINE / "jobs" / "pipes.py"


class Pipe:
    """A pipe whose poll answers come from a script: True/False, or an exception to raise."""

    def __init__(self, polls: list[object], recv: object = ("progress",)) -> None:
        self.polls = polls
        self.received = recv

    def poll(self, timeout: float = 0.0) -> bool:
        answer = self.polls.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return bool(answer)

    def recv(self) -> object:
        if isinstance(self.received, BaseException):
            raise self.received
        return self.received


def alive() -> bool:
    return True


def dead() -> bool:
    return False


def test_a_message_waiting_is_read() -> None:
    assert pipes.receive(Pipe([True]), 0.1, alive) == pipes.Message(("progress",))


def test_nothing_while_the_child_runs_is_empty() -> None:
    assert pipes.receive(Pipe([False]), 0.1, alive) is pipes.EMPTY


def test_the_last_message_of_a_child_that_has_exited_is_read() -> None:
    assert pipes.receive(Pipe([False, True], ("done",)), 0.1, dead) == pipes.Message(("done",))


def test_a_child_gone_with_nothing_left_is_ended() -> None:
    assert pipes.receive(Pipe([False, False]), 0.1, dead) is pipes.ENDED


def test_an_ended_pipe_never_raises() -> None:
    ended = BrokenPipeError(109, "The pipe has been ended")
    assert pipes.receive(Pipe([ended]), 0.1, alive) is pipes.ENDED  # on the wait
    assert pipes.receive(Pipe([False, ended]), 0.1, dead) is pipes.ENDED  # on the last look
    assert pipes.receive(Pipe([True], EOFError()), 0.1, alive) is pipes.ENDED  # on recv
    assert pipes.receive(Pipe([True], ended), 0.1, alive) is pipes.ENDED


def direct_reads(source: str) -> list[int]:
    """Lines calling `.poll(...)` or `.recv(...)` on anything."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("poll", "recv")
    ]


def test_the_scan_finds_direct_reads() -> None:
    assert direct_reads("x = pipe.poll(0)\ny = a.b.recv()\nz = poll(1)\n") == [1, 2]


def test_no_worker_reads_a_child_pipe_outside_the_helper() -> None:
    """Children (`*_child.py`) are left out: they block on their parent's orders, and a
    parent gone ends them."""
    found = {
        f"{path.relative_to(ENGINE)}:{line}"
        for path in WORKER_MODULES
        if path != HELPER and not path.name.endswith("_child.py")
        for line in direct_reads(path.read_text(encoding="utf-8"))
    }
    assert found == set()
    assert direct_reads(HELPER.read_text(encoding="utf-8"))  # the helper itself reads
