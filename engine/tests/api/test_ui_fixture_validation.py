"""Recorded model check session for the UI tests (spec 12 step 2).

The model check tests replay these engine responses: an empty project's report (also the
default answer of the UI test fakes when a project opens), then a model with problems on
two storeys and its report, then a fix and the report after it. Ground: C1 on A/1 (no
foundation), B1 from A/1 to B/1 (its end on B/1 unsupported); First: C2 at (3000, 2250)
with nothing below. Then C3 on B/1 holds B1's end.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_validation.py
"""

import json
import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES

FIXTURE = FIXTURES / "validation-session.json"

_GRID = {
    "grid_type": "orthogonal",
    "origin_x": 0,
    "origin_y": 0,
    "angle_deg": 0,
    "lines": [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "spacing": 6000},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "spacing": 4500},
    ],
}


def _column(x_mm: float, y_mm: float, storey: str) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x_mm, "y_mm": y_mm}, "storey_from": storey}


_B1 = {
    "type": "add_beam",
    "storey_id": "S1",
    "start": {"x_mm": 0, "y_mm": 0},
    "end": {"x_mm": 6000, "y_mm": 0},
}

# (name, method, route under /api/v1, body, expected status)
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("validate-empty", "POST", "validate", None, 200),
    ("c1", "POST", "commands", _column(0, 0, "S1"), 200),
    ("b1", "POST", "commands", _B1, 200),
    ("c2", "POST", "commands", _column(3000, 2250, "S2"), 200),
    ("validate-broken", "POST", "validate", None, 200),
    ("c3", "POST", "commands", _column(6000, 0, "S1"), 200),
    ("validate-fixed", "POST", "validate", None, 200),
]


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    path = tmp_path / "job.mtsd"
    created = client.post("/api/v1/project/create", json={"path": str(path)}, headers=headers)
    assert created.status_code == 200
    session = []
    for name, method, route, body, status in STEPS:
        response = client.request(method, f"/api/v1/{route}", json=body, headers=headers)
        assert response.status_code == status, (name, response.text)
        session.append(
            {
                "name": name,
                "method": method,
                "route": f"/api/v1/{route}",
                "body": body,
                "status": response.status_code,
                "response": _fixed(response.json()),
            }
        )
    client.post("/api/v1/project/close", headers=headers)
    return session


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {step["name"]: step["response"] for step in _record(tmp_path)}
    empty = by_name["validate-empty"]
    assert (empty["issues"], empty["can_analyse"]) == ([], True)
    broken = by_name["validate-broken"]
    assert [(i["rule_id"], i["select_keys"], i["storey_id"]) for i in broken["issues"]] == [
        ("BEAM_END_UNSUPPORTED", ["element:B1"], "S1"),
        ("COLUMN_NOTHING_BELOW", ["element:C2"], "S2"),
        ("NO_FOUNDATION", ["element:C1"], "S1"),
    ]
    assert broken["summary_text"] == "2 errors, 1 warning"
    assert broken["can_analyse"] is False
    assert all(i["extent"] is not None for i in broken["issues"])
    fixed = by_name["validate-fixed"]
    assert [(i["rule_id"], i["select_keys"]) for i in fixed["issues"]] == [
        ("COLUMN_NOTHING_BELOW", ["element:C2"]),
        ("NO_FOUNDATION", ["element:C1"]),
        ("NO_FOUNDATION", ["element:C3"]),
    ]
    # every model edit moves the model revision on; the UI marks its report out of date
    revisions = [by_name[n]["history"]["model_revision"] for n in ("c1", "b1", "c2", "c3")]
    assert revisions == sorted(revisions) and len(set(revisions)) == 4


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
