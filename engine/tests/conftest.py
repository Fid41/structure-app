"""Shared fixtures for the engine tests."""

import pytest

from engine.model.project import Project
from fixtures.building_15storey import build as build_15storey


@pytest.fixture(scope="session")
def building_15storey() -> Project:
    """The 15-storey model, built once per test session (once per worker under xdist)."""
    return build_15storey()
