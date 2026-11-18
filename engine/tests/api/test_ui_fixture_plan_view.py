"""Recorded plan views for the canvas UI tests (spec 09 step 3b).

The canvas tests draw these engine views, so line ends, dimension anchors, text angles,
dimension text, the extent and the cursor format are the engine's. Five views: an
orthogonal and a skewed grid in mm (default), the same project in m, the m project with
G2 hidden (model tree eye toggle), no grids, and the sample project with every record type
(element counts, foundations, a hidden grid).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_plan_view.py
"""

import json
import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

from .test_project import full_file
from .test_ui_fixtures import FIXTURES

FIXTURE = FIXTURES / "plan-views.json"
TOKEN = "fixture-token"
HEADERS = {TOKEN_HEADER: TOKEN}

ORTHOGONAL = {
    "lines": [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "offset": 6000},
        {"label": "C", "axis": "x", "offset": 12000},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "offset": 4500},
    ]
}
SKEWED = {
    "grid_type": "skewed",
    "angle_deg": 30,
    "origin_x": 20000,
    "origin_y": 0,
    "lines": [
        {"label": "P", "axis": "x", "offset": 0},
        {"label": "Q", "axis": "x", "offset": 5000},
        {"label": "R", "axis": "x", "offset": 10000},
        {"label": "10", "axis": "y", "offset": 0},
        {"label": "11", "axis": "y", "offset": 4000},
    ],
}


def _view(client: TestClient, method: str, route: str, body: Any = None) -> Any:
    response = client.request(method, f"/api/v1/project/{route}", json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["view"]


def _record(tmp_path: Path) -> dict[str, Any]:
    client = TestClient(create_app(TOKEN))
    path = tmp_path / "job.mtsd"
    assert (
        client.post("/api/v1/project/create", json={"path": str(path)}, headers=HEADERS).status_code
        == 200
    )
    empty = _view(client, "GET", "grids-storeys")
    _view(client, "POST", "grids", ORTHOGONAL)
    grids_mm = _view(client, "POST", "grids", SKEWED)
    settings = client.get("/api/v1/project/current", headers=HEADERS).json()["project"]["settings"]
    changed = client.post(
        "/api/v1/project/settings",
        json={"settings": settings | {"length_unit": "m"}},
        headers=HEADERS,
    )
    assert changed.status_code == 200, changed.text
    grids_m = _view(client, "GET", "grids-storeys")
    g2_hidden = _view(client, "POST", "grids/G2/visibility", {"visible": False})
    client.post("/api/v1/project/close", headers=HEADERS)
    # The sample project (every record type): storeys GF, L1 with elements, 3 foundations,
    # grid G2 hidden. For the model tree tests (unit 3.5c).
    sample_dir = tmp_path / "sample"
    sample_dir.mkdir()
    sample_path, _ = full_file(sample_dir)
    opened = client.post("/api/v1/project/open", json={"path": str(sample_path)}, headers=HEADERS)
    assert opened.status_code == 200, opened.text
    sample = _view(client, "GET", "grids-storeys")
    client.post("/api/v1/project/close", headers=HEADERS)
    return {
        "empty": empty,
        "grids_mm": grids_mm,
        "grids_m": grids_m,
        "g2_hidden_m": g2_hidden,
        "sample": sample,
    }


def test_recorded_views_hold_both_grids(tmp_path: Path) -> None:
    views = _record(tmp_path)
    assert views["empty"]["plan_extent"] is None
    grids = views["grids_mm"]["grids"]
    assert [(g["id"], g["grid_type"], len(g["lines"])) for g in grids] == [
        ("G1", "orthogonal", 5),
        ("G2", "skewed", 5),
    ]
    assert grids[1]["dimensions"][0]["texts"] == ["5000", "5000"]
    assert views["grids_m"]["grids"][1]["dimensions"][0]["texts"] == ["5.000", "5.000"]
    assert views["grids_m"]["cursor"]["unit_label"] == "m"
    assert views["grids_m"]["plan_extent"] == views["grids_mm"]["plan_extent"]
    hidden = views["g2_hidden_m"]
    assert [g["visible"] for g in hidden["grids"]] == [True, False]
    assert hidden["plan_extent"] == hidden["grids"][0]["extent"]
    sample = views["sample"]
    assert [s["id"] for s in sample["storeys"]] == ["GF", "L1"]
    assert sample["foundation_count"] == 3
    assert [g["visible"] for g in sample["grids"]] == [True, False]


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = _record(tmp_path)
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
