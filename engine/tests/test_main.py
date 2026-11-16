"""CLI entry point: argument validation and localhost-only binding."""

import io
import os
import threading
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
