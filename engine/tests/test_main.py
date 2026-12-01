"""CLI entry point: argument validation and localhost-only binding."""

import io
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from engine.__main__ import HOST, main, parse_args, start_stdin_watchdog, watch_stdin


def test_parse_args_reads_port_and_token() -> None:
    args = parse_args(["--port", "8123", "--token", "abc"])
    assert args.port == 8123
    assert args.token == "abc"


@pytest.mark.parametrize("port", ["0", "65536", "-1", "notaport"])
def test_parse_args_rejects_invalid_port(port: str) -> None:
    with pytest.raises(SystemExit):
        parse_args(["--port", port, "--token", "abc"])


def test_parse_args_rejects_empty_token() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--port", "8123", "--token", ""])


def test_parse_args_requires_both_arguments() -> None:
    with pytest.raises(SystemExit):
        parse_args([])


def test_main_binds_localhost_only(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(app: object, **kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    main(["--port", "8123", "--token", "abc"])
    assert calls == [{"host": "127.0.0.1", "port": 8123}]
    assert HOST == "127.0.0.1"


def test_parse_args_exit_on_stdin_close_defaults_off() -> None:
    assert parse_args(["--port", "8123", "--token", "abc"]).exit_on_stdin_close is False


def test_parse_args_reads_exit_on_stdin_close_flag() -> None:
    args = parse_args(["--port", "8123", "--token", "abc", "--exit-on-stdin-close"])
    assert args.exit_on_stdin_close is True


def test_watch_stdin_calls_on_close_at_eof() -> None:
    closed: list[bool] = []
    watch_stdin(io.BytesIO(b"ignored input"), lambda: closed.append(True))
    assert closed == [True]


def test_stdin_watchdog_thread_fires_when_pipe_closes() -> None:
    read_fd, write_fd = os.pipe()
    fired = threading.Event()
    with os.fdopen(read_fd, "rb") as reader:
        start_stdin_watchdog(reader, fired.set)
        assert not fired.wait(0.1)
        os.close(write_fd)
        assert fired.wait(5)


def test_main_starts_watchdog_only_when_flag_set(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: None)
    monkeypatch.setattr(
        "engine.__main__.start_stdin_watchdog", lambda stream, on_close: started.append(stream)
    )
    main(["--port", "8123", "--token", "abc"])
    assert started == []
    main(["--port", "8123", "--token", "abc", "--exit-on-stdin-close"])
    assert len(started) == 1


def test_parse_args_dev_defaults_off_and_reads_flag() -> None:
    assert parse_args(["--port", "8123", "--token", "abc"]).dev is False
    assert parse_args(["--port", "8123", "--token", "abc", "--dev"]).dev is True


def test_main_passes_dev_flag_to_app(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, bool]] = []

    def fake_create_app(token: str, *, dev_routes: bool = False) -> object:
        calls.append((token, dev_routes))
        return object()

    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: None)
    monkeypatch.setattr("engine.__main__.create_app", fake_create_app)
    main(["--port", "8123", "--token", "abc"])
    main(["--port", "8123", "--token", "abc", "--dev"])
    assert calls == [("abc", False), ("abc", True)]


def test_shutdown_and_exit_saves_before_exiting() -> None:
    from engine.__main__ import shutdown_and_exit
    from engine.io.session import ProjectSession

    calls: list[str] = []

    class FakeSession(ProjectSession):
        def shutdown(self) -> None:
            calls.append("shutdown")

    shutdown_and_exit(FakeSession(), exit_now=lambda: calls.append("exit"))
    assert calls == ["shutdown", "exit"]


# A process whose stdin is a pipe runs the watchdog on it, then spawns a child (as the
# engine started by the desktop app does for DXF inspect and analysis jobs).
_SPAWN_UNDER_WATCHDOG = """
import multiprocessing, sys
from engine.__main__ import start_stdin_watchdog
from jobs.analysis_children import echo_child

if __name__ == "__main__":
    start_stdin_watchdog(sys.stdin.buffer, lambda: None)
    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    child = context.Process(target=echo_child, args=(send,), daemon=True)
    child.start()
    print(receive.recv() if receive.poll(20) else "child never started", flush=True)
    child.join(5)
"""


@pytest.mark.timing
def test_a_child_spawned_under_the_stdin_watchdog_starts(tmp_path: Path) -> None:
    """Windows: a blocking read of the stdin pipe stopped inherited-stdin children starting
    (spec 17 step 2c real-app check); the watchdog polls the pipe instead."""
    script = tmp_path / "spawn_under_watchdog.py"
    script.write_text(_SPAWN_UNDER_WATCHDOG, encoding="utf-8")
    tests = Path(__file__).resolve().parent
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(tests.parent / "src"), str(tests)])}
    process = subprocess.Popen(
        [sys.executable, str(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )
    answer: list[str] = []
    assert process.stdout is not None and process.stdin is not None
    stdout = process.stdout
    reader = threading.Thread(target=lambda: answer.append(stdout.readline()), daemon=True)
    reader.start()
    reader.join(60)  # stdin stays open (the watchdog is watching it) until the answer
    try:
        assert [a.strip() for a in answer] == ["started"], "the spawned child never started"
    finally:
        process.stdin.close()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(10)
        stdout.close()
        if process.stderr is not None:
            process.stderr.close()
