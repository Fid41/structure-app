"""Smoke test: the engine package imports and exposes a version string."""

import engine


def test_package_has_version() -> None:
    assert isinstance(engine.__version__, str)
    assert engine.__version__ != ""
