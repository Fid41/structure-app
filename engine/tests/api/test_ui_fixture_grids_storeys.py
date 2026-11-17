"""Recorded grid and storey session for the UI tests (spec 09 step 2b).

The UI replays these engine responses instead of a hand-written fake, so the tables show
exactly what the engine sends. Each step is one request the Grids & Storeys screen makes,
in order; each response is the engine's, with the file path and times made fixed.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_grids_storeys.py
"""

import json
import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

from .test_ui_fixtures import FIXTURES

FIXTURE = FIXTURES / "grids-storeys-session.json"
FIXED_PATH = "C:\\Projects\\job.mtsd"
FIXED_TIME = "2026-11-17T09:00:00Z"

_GRID = {"grid_type": "orthogonal", "origin_x_m": 0, "origin_y_m": 0, "angle_deg": 0}
_SKEWED = _GRID | {"grid_type": "skewed", "angle_deg": 30}

# (name, method, route under /api/v1/project, body). Bodies are what the screen sends.
STEPS: list[tuple[str, str, str, Any]] = [
    ("load", "GET", "grids-storeys", None),
    ("add-ground", "POST", "storeys", {"name": "Ground", "height_m": 3.5}),
    ("add-level-1", "POST", "storeys", {"name": "Level 1", "height_m": 3}),
    ("add-roof", "POST", "storeys", {"name": "Roof", "height_m": 3}),
    ("ground-height", "PUT", "storeys/S1", {"name": "Ground", "height_m": 4}),
    ("rename-roof", "PUT", "storeys/S3", {"name": "Roof level", "height_m": 3}),
    ("duplicate-name", "PUT", "storeys/S3", {"name": "Ground", "height_m": 3}),
    # "Move up" on Level 1 in the top-down table: above the roof level.
    ("move-level-1-up", "POST", "storeys/order", {"ids": ["S1", "S3", "S2"]}),
    ("base-level", "POST", "storeys/base-level", {"base_level_m": -1.2}),
    ("delete-level-1", "DELETE", "storeys/S2", None),
    ("add-grid", "POST", "grids", _GRID | {"lines": []}),
    ("x-bays", "POST", "grids/G1/lines", {"axis": "x", "text": "5 × 6.0"}),
    ("y-bays", "POST", "grids/G1/lines", {"axis": "y", "text": "3x4.5"}),
    ("bad-bays", "POST", "grids/G1/lines", {"axis": "x", "text": "5 x 6,0"}),
    ("x-line", "POST", "grids/G1/lines", {"axis": "x", "spacing_m": 3, "label": "G"}),
    ("y-line-label", "POST", "grids/G1/lines", {"axis": "y", "spacing_m": 4, "label": "Y5"}),
]

# Edits that rebuild grid G1 from the view after the steps above. X lines A..G at
# 0, 6, 12, 18, 24, 30, 33; Y lines 1..4 at 0, 4.5, 9, 13.5 and Y5 at 17.5.
_Y_LINES = [
    {"label": "1", "axis": "y", "offset_m": 0},
    {"label": "2", "axis": "y", "spacing_m": 4.5},
    {"label": "3", "axis": "y", "spacing_m": 4.5},
    {"label": "4", "axis": "y", "spacing_m": 4.5},
    {"label": "Y5", "axis": "y", "spacing_m": 4},
]


def _x_lines(spacings: list[tuple[str, float]]) -> list[dict[str, Any]]:
    first, *rest = spacings
    return [{"label": first[0], "axis": "x", "offset_m": first[1]}] + [
        {"label": label, "axis": "x", "spacing_m": spacing} for label, spacing in rest
    ]


STEPS += [
    # Spacing of C edited 6 → 7.5: the lines after C move with it.
    (
        "edit-spacing-c",
        "PUT",
        "grids/G1",
        _GRID
        | {
            "lines": _x_lines(
                [("A", 0), ("B", 6), ("C", 7.5), ("D", 6), ("E", 6), ("F", 6), ("G", 3)]
            )
            + _Y_LINES
        },
    ),
    # Move D up (above C in the table): the bays swap order.
    (
        "move-d-up",
        "PUT",
        "grids/G1",
        _GRID
        | {
            "lines": _x_lines(
                [("A", 0), ("B", 6), ("D", 6), ("C", 7.5), ("E", 6), ("F", 6), ("G", 3)]
            )
            + _Y_LINES
        },
    ),
    # Delete B: every other line stays where it is (sent as offsets; A-B and B-D merge).
    (
        "delete-b",
        "PUT",
        "grids/G1",
        _GRID
        | {
            "lines": [
                {"label": label, "axis": "x", "offset_m": offset}
                for label, offset in (
                    ("A", 0),
                    ("D", 12),
                    ("C", 19.5),
                    ("E", 25.5),
                    ("F", 31.5),
                    ("G", 34.5),
                )
            ]
            + [
                {"label": "1", "axis": "y", "offset_m": 0},
                {"label": "2", "axis": "y", "offset_m": 4.5},
                {"label": "3", "axis": "y", "offset_m": 9},
                {"label": "4", "axis": "y", "offset_m": 13.5},
                {"label": "Y5", "axis": "y", "offset_m": 17.5},
            ]
        },
    ),
    ("add-skewed", "POST", "grids", _SKEWED | {"lines": []}),
    ("skewed-origin-x", "PUT", "grids/G2", _SKEWED | {"origin_x_m": 12, "lines": []}),
    (
        "skewed-origin-y",
        "PUT",
        "grids/G2",
        _SKEWED | {"origin_x_m": 12, "origin_y_m": -0.3, "lines": []},
    ),
    # Empty axis: "Add line" adds the origin line alone, then lines at a spacing.
    ("skewed-first-line", "POST", "grids/G2/lines", {"axis": "x", "label": "A"}),
    ("skewed-second-line", "POST", "grids/G2/lines", {"axis": "x", "spacing_m": 5, "label": "B"}),
    ("delete-skewed", "DELETE", "grids/G2", None),
]


def _fixed(response: Any) -> Any:
    if isinstance(response, dict) and "project" in response:
        response["path"] = FIXED_PATH
        response["project"]["meta"]["created"] = FIXED_TIME
        response["project"]["meta"]["modified"] = FIXED_TIME
    return response


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    path = tmp_path / "job.mtsd"
    created = client.post("/api/v1/project/create", json={"path": str(path)}, headers=headers)
    assert created.status_code == 200
    session = []
    for name, method, route, body in STEPS:
        response = client.request(method, f"/api/v1/project/{route}", json=body, headers=headers)
        expected = 422 if name in {"duplicate-name", "bad-bays"} else 200
        assert response.status_code == expected, (name, response.text)
        session.append(
            {
                "name": name,
                "method": method,
                "route": f"/api/v1/project/{route}",
                "body": body,
                "status": response.status_code,
                "response": _fixed(response.json()),
            }
        )
    client.post("/api/v1/project/close", headers=headers)
    return session


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {step["name"]: step["response"] for step in _record(tmp_path)}
    storeys = by_name["delete-level-1"]["view"]["storeys"]
    assert [(s["name"], s["level_text"]) for s in storeys] == [
        ("Ground", "\N{MINUS SIGN}1.200"),
        ("Roof level", "+2.800"),
    ]
    lines = by_name["delete-b"]["view"]["grids"][0]["lines"]
    x = [(g["label"], g["offset_text"], g["spacing_text"]) for g in lines if g["axis"] == "x"]
    assert x == [
        ("A", "0.000", None),
        ("D", "12.000", "12.000"),
        ("C", "19.500", "7.500"),
        ("E", "25.500", "6.000"),
        ("F", "31.500", "6.000"),
        ("G", "34.500", "3.000"),
    ]
    assert by_name["bad-bays"]["detail"] == '"5 x 6,0": use a decimal point, e.g. "5 × 6.0"'


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
