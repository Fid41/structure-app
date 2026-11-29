"""Levels for the 3D view (spec 13 step 1), display only: storey bottom and top in world mm;
foundations with their underside at the founding depth below the base level and a nominal
thickness above it (pad / combined 500 mm, strip 300 mm); a soil without a founding depth
gives 1000 mm and the foundation is marked to be drawn ghosted (founder)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app

from .test_commands import SOIL, call, open_with_grid
from .test_project import TOKEN


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")  # S1 Ground 3500, S2 First 3000
    return client


def _command(client: TestClient, body: dict[str, Any]) -> Any:
    return call(client, "POST", "commands", body)


def _column(client: TestClient, x: float, y: float) -> str:
    body = {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"}
    return str(_command(client, body)["created"][0])


def _soil(client: TestClient, **fields: Any) -> str:
    return str(_command(client, {"type": "add_soil", **SOIL, **fields})["created"][0])


def _foundations(client: TestClient) -> dict[str, Any]:
    view = call(client, "GET", "project/grids-storeys")["view"]
    return {f["id"]: f for f in view["foundations"]}


def test_storeys_carry_their_bottom_and_top_in_world_mm(client: TestClient) -> None:
    view = call(client, "GET", "project/grids-storeys")["view"]
    assert [(s["bottom_mm"], s["top_mm"]) for s in view["storeys"]] == [
        (0.0, 3500.0),
        (3500.0, 6500.0),
    ]
    moved = call(client, "POST", "project/storeys/base-level", {"base_level_m": -1.2})
    assert [(s["bottom_mm"], s["top_mm"]) for s in moved["view"]["storeys"]] == [
        (-1200.0, 2300.0),
        (2300.0, 5300.0),
    ]


def test_pad_and_combined_are_500_mm_from_the_founding_depth(client: TestClient) -> None:
    soil = _soil(client, founding_depth=1500)
    c1, c2, c3 = _column(client, 0, 0), _column(client, 6000, 0), _column(client, 6000, 4500)
    _command(
        client,
        {"type": "add_foundation", "foundation_type": "pad", "supports": [c1], "soil_ref": soil},
    )
    _command(
        client,
        {
            "type": "add_foundation",
            "foundation_type": "combined",
            "supports": [c2, c3],
            "soil_ref": soil,
        },
    )
    found = _foundations(client)
    assert (found["F1"]["bottom_mm"], found["F1"]["top_mm"], found["F1"]["depth_assumed"]) == (
        -1500.0,
        -1000.0,
        False,
    )
    assert (found["F2"]["bottom_mm"], found["F2"]["top_mm"]) == (-1500.0, -1000.0)


def test_strip_is_300_mm_and_follows_the_base_level(client: TestClient) -> None:
    soil = _soil(client, founding_depth=1200)
    wall = {
        "type": "add_wall",
        "storey_from": "S1",
        "points": [{"x_mm": 0, "y_mm": 0}, {"x_mm": 6000, "y_mm": 0}],
    }
    w1 = _command(client, wall)["created"][0]
    _command(
        client,
        {"type": "add_foundation", "foundation_type": "strip", "supports": [w1], "soil_ref": soil},
    )
    assert (_foundations(client)["F1"]["bottom_mm"], _foundations(client)["F1"]["top_mm"]) == (
        -1200.0,
        -900.0,
    )
    call(client, "POST", "project/storeys/base-level", {"base_level_m": -0.5})
    # below the base level of the lowest storey: -500 - 1200
    assert (_foundations(client)["F1"]["bottom_mm"], _foundations(client)["F1"]["top_mm"]) == (
        -1700.0,
        -1400.0,
    )


def test_no_founding_depth_gives_1000_mm_and_is_marked_ghosted(client: TestClient) -> None:
    soil = _soil(client)
    c1 = _column(client, 0, 0)
    _command(
        client,
        {"type": "add_foundation", "foundation_type": "pad", "supports": [c1], "soil_ref": soil},
    )
    f1 = _foundations(client)["F1"]
    assert (f1["bottom_mm"], f1["top_mm"], f1["depth_assumed"]) == (-1000.0, -500.0, True)
    edited = {"type": "edit_soil", "id": soil, "founding_depth": 2000}
    _command(client, edited)
    f1 = _foundations(client)["F1"]
    assert (f1["bottom_mm"], f1["top_mm"], f1["depth_assumed"]) == (-2000.0, -1500.0, False)
