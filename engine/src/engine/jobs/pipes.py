"""Reading a child process's pipe in the parent, in one place.

Every background worker (analysis/design jobs, DXF inspect, column fixes) reads its child's
messages through `receive`. A child that has died, or a pipe that has ended with it, never
raises here: on Windows `poll` as well as `recv` can raise BrokenPipeError ("The pipe has
been ended", WinError 109), and EOFError arrives when the child closed its end. A message
sent just before the child exited is still read.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol


class _Readable(Protocol):
    def poll(self, timeout: float = ...) -> bool: ...
    def recv(self) -> object: ...


@dataclass(frozen=True)
class Message:
    """One message from the child."""

    value: object


class _Empty:
    """Nothing within the wait; the child is still running."""


class _Ended:
    """The child has gone (or its pipe has ended) and nothing is left to read."""


EMPTY: Final = _Empty()
ENDED: Final = _Ended()
Received = Message | _Empty | _Ended


def receive(pipe: _Readable, timeout_s: float, alive: Callable[[], bool]) -> Received:
    """Wait up to `timeout_s` for the child's next message."""
    try:
        if pipe.poll(timeout_s):
            return Message(pipe.recv())
        if alive():
            return EMPTY
        if pipe.poll(0):  # the last message arrived as it exited
            return Message(pipe.recv())
    except (EOFError, OSError):  # OSError covers BrokenPipeError on Windows
        pass
    return ENDED
