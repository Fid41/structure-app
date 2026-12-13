"""Windows' broken-pipe behaviour, made deterministic for the worker tests.

On Windows a pipe whose other end belonged to a child that has died can raise
`BrokenPipeError` from `poll` (PeekNamedPipe, WinError 109) or `send` (WriteFile, WinError
232), but only sometimes: it depends on when the handles close. `break_pipes_of(owner)` wraps
the owner's spawn context so that every pipe it creates raises on poll and send once every
child it started has exited, as the worst case on Windows does.
"""

from typing import Any

import pytest

REAP_s = 0.2  # a killed child is reaped well within this


class _Context:
    def __init__(self, real: Any, pipes: list[Any], children: list[Any]) -> None:
        self._real, self._pipes, self._children = real, pipes, children

    def Pipe(self, duplex: bool = True) -> tuple[Any, Any]:  # noqa: N802 - mirrors the context
        ends = self._real.Pipe(duplex=duplex)
        self._pipes.extend(ends)
        return ends  # type: ignore[no-any-return]

    def Process(self, *args: Any, **kwargs: Any) -> Any:  # noqa: N802
        process = self._real.Process(*args, **kwargs)
        self._children.append(process)
        return process

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def break_pipes_of(monkeypatch: pytest.MonkeyPatch, owner: Any) -> None:
    pipes: list[Any] = []
    children: list[Any] = []
    real = owner._context
    monkeypatch.setattr(owner, "_context", _Context(real, pipes, children))
    probe, other = real.Pipe(duplex=False)
    kind = type(probe)
    probe.close()
    other.close()

    def ended(connection: Any) -> bool:
        return any(c is connection for c in pipes) and all(p.exitcode is not None for p in children)

    real_poll, real_send = kind.poll, kind.send

    def poll(self: Any, timeout: float | None = 0.0) -> bool:
        ready = ended(self) or real_poll(self, timeout)
        if ready and any(c is self for c in pipes):
            for child in children:  # a wait woken by a dying child: let it be reaped
                child.join(REAP_s)
        if ended(self):  # before or during the wait
            raise BrokenPipeError(109, "The pipe has been ended")
        return bool(ready)

    def send(self: Any, obj: Any) -> None:
        if ended(self):
            raise BrokenPipeError(232, "The pipe is being closed")
        real_send(self, obj)

    monkeypatch.setattr(kind, "poll", poll)
    monkeypatch.setattr(kind, "send", send)
