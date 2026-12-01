"""CLI entry: python -m engine --port <int> --token <str> [--exit-on-stdin-close] [--dev]."""

import argparse
import ctypes
import multiprocessing
import os
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import BinaryIO

import uvicorn

from engine.api import create_app
from engine.io.session import ProjectSession

HOST = "127.0.0.1"
MIN_PORT = 1
MAX_PORT = 65535
STDIN_READ_BYTES = 1024
STDIN_POLL_s = 0.25  # how often a Windows stdin pipe is checked


@dataclass(frozen=True)
class EngineArgs:
    """Validated command-line arguments."""

    port: int
    token: str
    exit_on_stdin_close: bool = False
    dev: bool = False


def _port(value: str) -> int:
    port = int(value)
    if not MIN_PORT <= port <= MAX_PORT:
        raise argparse.ArgumentTypeError(f"port must be {MIN_PORT}-{MAX_PORT}, got {port}")
    return port


def _token(value: str) -> str:
    if not value:
        raise argparse.ArgumentTypeError("token must not be empty")
    return value


def parse_args(argv: Sequence[str] | None = None) -> EngineArgs:
    """Parse and validate the engine's command-line arguments."""
    parser = argparse.ArgumentParser(prog="python -m engine", description="Run the engine API.")
    parser.add_argument("--port", type=_port, required=True, help="TCP port on 127.0.0.1")
    parser.add_argument("--token", type=_token, required=True, help="Per-session auth token")
    parser.add_argument(
        "--exit-on-stdin-close",
        action="store_true",
        help="Exit when stdin reaches EOF (the parent app died). Used by the desktop app.",
    )
    parser.add_argument(
        "--dev", action="store_true", help="Mount development-only routes under /api/v1/dev."
    )
    namespace = parser.parse_args(argv)
    return EngineArgs(
        port=namespace.port,
        token=namespace.token,
        exit_on_stdin_close=namespace.exit_on_stdin_close,
        dev=namespace.dev,
    )


def watch_stdin(stream: BinaryIO, on_close: Callable[[], None]) -> None:
    """Wait until `stream` reaches EOF, then call `on_close`.

    The desktop app holds the write end of our stdin pipe. If it dies, even by a hard kill,
    the OS closes the pipe and we see EOF, so the engine never outlives the app.

    On Windows a pipe is polled (`PeekNamedPipe`) instead of read with a blocking call: while
    one thread has a synchronous read pending on the pipe, a child process that inherits it
    as its stdin blocks at start-up, so spawned job children (DXF inspect, analysis) never
    started from the desktop app (spec 17 step 2c, found in the real-app check).
    """
    pipe = _windows_pipe(stream)
    if pipe is None:
        while stream.read(STDIN_READ_BYTES):
            pass
    else:
        fd, handle = pipe
        while (waiting := _peek(handle)) is not None:
            if waiting:
                os.read(fd, min(waiting, STDIN_READ_BYTES))  # returns at once: data is there
            else:
                time.sleep(STDIN_POLL_s)
    on_close()


def _windows_pipe(stream: BinaryIO) -> tuple[int, int] | None:
    """(file descriptor, OS handle) of `stream` when it is a pipe on Windows, else None."""
    if sys.platform != "win32":
        return None
    import msvcrt

    try:
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None
    handle = msvcrt.get_osfhandle(fd)
    file_type_pipe = 3  # FILE_TYPE_PIPE
    return (fd, handle) if ctypes.windll.kernel32.GetFileType(handle) == file_type_pipe else None


def _peek(handle: int) -> int | None:
    """Bytes waiting in the pipe, or None once it is broken (the writer has gone)."""
    if sys.platform != "win32":
        return None
    waiting = ctypes.c_ulong(0)
    ok = ctypes.windll.kernel32.PeekNamedPipe(
        ctypes.c_void_p(handle), None, 0, None, ctypes.byref(waiting), None
    )
    return waiting.value if ok else None


def _exit_now() -> None:
    # Hard exit from a background thread.
    os._exit(0)


def shutdown_and_exit(session: ProjectSession, exit_now: Callable[[], None] = _exit_now) -> None:
    """The app died: save pending changes and release the project lock, then exit."""
    session.shutdown()
    exit_now()


def start_stdin_watchdog(stream: BinaryIO, on_close: Callable[[], None] = _exit_now) -> None:
    """Run `watch_stdin` on a daemon thread."""
    threading.Thread(
        target=watch_stdin, args=(stream, on_close), name="stdin-watchdog", daemon=True
    ).start()


def main(argv: Sequence[str] | None = None) -> None:
    """Start the engine API on 127.0.0.1 only."""
    args = parse_args(argv)
    app = create_app(args.token, dev_routes=args.dev)
    if args.exit_on_stdin_close:
        session: ProjectSession = app.state.project_session
        start_stdin_watchdog(sys.stdin.buffer, lambda: shutdown_and_exit(session))
    uvicorn.run(app, host=HOST, port=args.port)


if __name__ == "__main__":
    # A frozen (PyInstaller) engine starts its DXF inspect children through this entry
    # point; freeze_support lets such a child run its task instead of the engine (spec 11).
    multiprocessing.freeze_support()
    main()
