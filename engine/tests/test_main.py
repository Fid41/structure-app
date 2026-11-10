"""CLI entry point: argument validation and localhost-only binding."""

from typing import Any

import pytest
import uvicorn

from engine.__main__ import HOST, main, parse_args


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
