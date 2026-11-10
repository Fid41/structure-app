"""CLI entry: python -m engine --port <int> --token <str>."""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass

import uvicorn

from engine.api import create_app

HOST = "127.0.0.1"
MIN_PORT = 1
MAX_PORT = 65535


@dataclass(frozen=True)
class EngineArgs:
    """Validated command-line arguments."""

    port: int
    token: str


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
    namespace = parser.parse_args(argv)
    return EngineArgs(port=namespace.port, token=namespace.token)


def main(argv: Sequence[str] | None = None) -> None:
    """Start the engine API on 127.0.0.1 only."""
    args = parse_args(argv)
    uvicorn.run(create_app(args.token), host=HOST, port=args.port)


if __name__ == "__main__":
    main()
