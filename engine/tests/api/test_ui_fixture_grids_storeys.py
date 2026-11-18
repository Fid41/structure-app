"""Recorded grid and storey session for the UI tests (spec 09 step 2b).

The UI replays these engine responses instead of a hand-written fake, so the tables show
exactly what the engine sends. Each step is one request the Grids & Storeys screen makes,
in order, in the default length unit (mm); each response is the engine's, with the file
path and times made fixed.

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

_GRID = {"grid_type": "orthogonal", "origin_x": 0, "origin_y": 0, "angle_deg": 0}
_SKEWED = _GRID | {"grid_type": "skewed", "angle_deg": 30}

# (name, method, route under /api/v1/project, body). Bodies are what the screen sends.
STEPS: list[tuple[str, str, str, Any]] = [
    ("load", "GET", "grids-storeys", None),
    ("add-ground", "POST", "storeys", {"name": "Ground", "height": 3500}),
    ("add-level-1", "POST", "storeys", {"name": "Level 1", "height": 3000}),
    ("add-roof", "POST", "storeys", {"name": "Roof", "height": 3000}),
    ("ground-height", "PUT", "storeys/S1", {"name": "Ground", "height": 4000}),
    ("rename-roof", "PUT", "storeys/S3", {"name": "Roof level", "height": 3000}),
    ("duplicate-name", "PUT", "storeys/S3", {"name": "Ground", "height": 3000}),
    # "Move up" on Level 1 in the top-down table: above the roof level.
    ("move-level-1-up", "POST", "storeys/order", {"ids": ["S1", "S3", "S2"]}),
    ("base-level", "POST", "storeys/base-level", {"base_level_m": -1.2}),
    ("delete-level-1", "DELETE", "storeys/S2", None),
    ("add-grid", "POST", "grids", _GRID | {"lines": []}),
    ("x-bays", "POST", "grids/G1/lines", {"axis": "x", "text": "5 × 6000"}),
    ("y-bays", "POST", "grids/G1/lines", {"axis": "y", "text": "3x4500"}),
    ("bad-bays", "POST", "grids/G1/lines", {"axis": "x", "text": "5 x 6,000"}),
    ("x-line", "POST", "grids/G1/lines", {"axis": "x", "spacing": 3000, "label": "G"}),
    ("y-line-label", "POST", "grids/G1/lines", {"axis": "y", "spacing": 4000, "label": "Y5"}),
]

# Edits that rebuild grid G1 from the view after the steps above (mm). X lines A..G at
# 0, 6000, ..., 30000, 33000; Y lines 1..4 at 0, 4500, 9000, 13500 and Y5 at 17500.
_Y_LINES = [
    {"label": "1", "axis": "y", "offset": 0},
    {"label": "2", "axis": "y", "spacing": 4500},
    {"label": "3", "axis": "y", "spacing": 4500},
    {"label": "4", "axis": "y", "spacing": 4500},
    {"label": "Y5", "axis": "y", "spacing": 4000},
]


def _x_lines(spacings: list[tuple[str, float]]) -> list[dict[str, Any]]:
    first, *rest = spacings
    return [{"label": first[0], "axis": "x", "offset": first[1]}] + [
        {"label": label, "axis": "x", "spacing": spacing} for label, spacing in rest
    ]


STEPS += [
    # Spacing of C edited 6000 → 7500: the lines after C move with it.
    (
        "edit-spacing-c",
        "PUT",
        "grids/G1",
        _GRID
        | {
            "lines": _x_lines(
                [
                    ("A", 0),
                    ("B", 6000),
                    ("C", 7500),
                    ("D", 6000),
                    ("E", 6000),
                    ("F", 6000),
                    ("G", 3000),
                ]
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
                [
                    ("A", 0),
                    ("B", 6000),
                    ("D", 6000),
                    ("C", 7500),
                    ("E", 6000),
                    ("F", 6000),
                    ("G", 3000),
                ]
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
                {"label": label, "axis": "x", "offset": offset}
                for label, offset in (
                    ("A", 0),
                    ("D", 12000),
                    ("C", 19500),
                    ("E", 25500),
                    ("F", 31500),
                    ("G", 34500),
                )
            ]
            + [
                {"label": "1", "axis": "y", "offset": 0},
                {"label": "2", "axis": "y", "offset": 4500},
                {"label": "3", "axis": "y", "offset": 9000},
                {"label": "4", "axis": "y", "offset": 13500},
                {"label": "Y5", "axis": "y", "offset": 17500},
            ]
        },
    ),
    ("add-skewed", "POST", "grids", _SKEWED | {"lines": []}),
    ("skewed-origin-x", "PUT", "grids/G2", _SKEWED | {"origin_x": 12000, "lines": []}),
    (
        "skewed-origin-y",
        "PUT",
        "grids/G2",
        _SKEWED | {"origin_x": 12000, "origin_y": -300, "lines": []},
    ),
    # Empty axis: "Add line" adds the origin line alone, then lines at a spacing.
    ("skewed-first-line", "POST", "grids/G2/lines", {"axis": "x", "label": "A"}),
    ("skewed-second-line", "POST", "grids/G2/lines", {"axis": "x", "spacing": 5000, "label": "B"}),
    # Model tree eye toggle (unit 3.5c): hide the skewed grid, then show it again.
    ("hide-skewed", "POST", "grids/G2/visibility", {"visible": False}),
    ("show-skewed", "POST", "grids/G2/visibility", {"visible": True}),
    # Model explorer expanded state (unit 3.5d): expand G1 from the default, then
    # "Collapse all" (everything except the root).
    (
        "expand-g1",
        "POST",
        "view/tree",
        {"expanded": ["project", "grids", "storeys", "grid:G1"]},
    ),
    ("collapse-all", "POST", "view/tree", {"expanded": ["project"]}),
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
        ("A", "0", None),
        ("D", "12000", "12000"),
        ("C", "19500", "7500"),
        ("E", "25500", "6000"),
        ("F", "31500", "6000"),
        ("G", "34500", "3000"),
    ]
    assert by_name["bad-bays"]["detail"] == (
        '"5 x 6,000": no commas (use a decimal point, no thousands separator), e.g. "5 × 6000"'
    )
    assert by_name["load"]["view"]["length_unit_label"] == "mm"


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
