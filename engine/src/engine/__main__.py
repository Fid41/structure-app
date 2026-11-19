"""CLI entry: python -m engine --port <int> --token <str> [--exit-on-stdin-close] [--dev]."""

import argparse
import multiprocessing
import os
import sys
import threading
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
    """Block until `stream` reaches EOF, then call `on_close`.

    The desktop app holds the write end of our stdin pipe. If it dies, even by a hard kill,
    the OS closes the pipe and we see EOF, so the engine never outlives the app.
    """
    while stream.read(STDIN_READ_BYTES):
        pass
    on_close()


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
