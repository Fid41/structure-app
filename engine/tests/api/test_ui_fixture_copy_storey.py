"""Recorded copy storey session for the UI tests (spec 10 step 5).

The Copy storey dialog test replays these engine responses: every dry run the dialog sends
when the targets change, the copy itself and the undo. Ground holds a one-bay frame; Second
has a beam along line 1 from A/1 to (3000, 0), so B1 and its slab cannot come across there.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_copy_storey.py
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

FIXTURE = FIXTURES / "copy-storey-session.json"

_LINES = [
    {"label": "A", "axis": "x", "offset": 0},
    {"label": "B", "axis": "x", "spacing": 6000},
    {"label": "1", "axis": "y", "offset": 0},
    {"label": "2", "axis": "y", "spacing": 4500},
]
_GRID = {"grid_type": "orthogonal", "origin_x": 0, "origin_y": 0, "angle_deg": 0}


def _column(x_mm: float, y_mm: float) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x_mm, "y_mm": y_mm}, "storey_from": "S1"}


def _beam(storey: str, a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    return {"type": "add_beam", "storey_id": storey, "start": a, "end": b}


def _copy(targets: list[str], dry_run: bool) -> dict[str, Any]:
    """As the dialog sends it."""
    return {"type": "copy_storey", "source": "S1", "targets": targets, "dry_run": dry_run}


def _node(node: str) -> dict[str, str]:
    return {"node": node}


# (name, method, route under /api/v1, body, expected status)
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID | {"lines": _LINES}, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("add-second", "POST", "project/storeys", {"name": "Second", "height": 3000}, 200),
    ("c1", "POST", "commands", _column(0, 0), 200),
    ("c2", "POST", "commands", _column(6000, 0), 200),
    ("c3", "POST", "commands", _column(6000, 4500), 200),
    ("c4", "POST", "commands", _column(0, 4500), 200),
    ("b1", "POST", "commands", _beam("S1", _node("N1"), _node("N2")), 200),
    ("b2", "POST", "commands", _beam("S1", _node("N2"), _node("N3")), 200),
    ("b3", "POST", "commands", _beam("S1", _node("N3"), _node("N4")), 200),
    ("b4", "POST", "commands", _beam("S1", _node("N4"), _node("N1")), 200),
    (
        "slab",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 3000, "y_mm": 2000}},
        200,
    ),
    (
        "beam-on-second",
        "POST",
        "commands",
        _beam("S3", _node("N1"), {"x_mm": 3000, "y_mm": 0}),
        200,
    ),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("preview-first", "POST", "commands", _copy(["S2"], dry_run=True), 200),
    ("preview-both", "POST", "commands", _copy(["S2", "S3"], dry_run=True), 200),
    ("copy-both", "POST", "commands", _copy(["S2", "S3"], dry_run=False), 200),
    ("preview-again", "POST", "commands", _copy(["S2"], dry_run=True), 200),
    ("copy-undo", "POST", "undo", None, 200),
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
    assert by_name["preview-first"]["copy_report"]["summary_text"] == "9 copied"
    both = by_name["preview-both"]["copy_report"]
    assert both["summary_text"] == "16 copied, 2 skipped: 1 overlaps, 1 no closed panel"
    assert [(s["source_id"], s["storey_id"], s["detail"]) for s in both["skipped"]] == [
        ("B1", "S3", "overlaps B5"),
        ("S1", "S3", "no closed panel"),
    ]
    assert by_name["copy-both"]["copy_report"] == both
    assert by_name["copy-both"]["history"]["undo_label"] == (
        "Copy Ground to First, Second (16 elements)"
    )
    assert by_name["preview-again"]["copy_report"]["summary_text"] == (
        "0 copied, 9 skipped: already there"
    )
    assert by_name["copy-undo"]["history"]["redo_label"] == (
        "Copy Ground to First, Second (16 elements)"
    )


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
