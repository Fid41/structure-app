"""Recorded loads session for the UI tests (spec 14 step 2).

The Loads UI tests replay these engine responses. Two bays 0-6000-12000 × 0-4500 of beams on
Ground (B1 bottom-left, B2 middle, B3 left, B4 top-left, B5 bottom-right, B6 right, B7
top-right), slabs S1 (left) and S2 (right), columns C1 on A/1 and C2 on B/1. After every
model edit the UI reads GET /project/loads then GET /project/loads/combinations, so each
edit here is followed by those two reads.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_loads.py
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

FIXTURE = FIXTURES / "loads-session.json"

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


def _beam(x1: float, y1: float, x2: float, y2: float) -> dict[str, Any]:
    return {
        "type": "add_beam",
        "storey_id": "S1",
        "start": {"x_mm": x1, "y_mm": y1},
        "end": {"x_mm": x2, "y_mm": y2},
    }


def _column(x: float, y: float) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"}


WALL_A = {
    "mode": "unit_weight",
    "height": 3000,
    "thickness_mm": 225,
    "unit_weight_kN_per_m3": 20,
    "openings_percent": 0,
}
WALL_B = {"mode": "area_weight", "height": 3000, "weight_kN_per_m2": 3.6, "openings_percent": 20}

OFFICE = [
    {"load_type": "superimposed_dead", "value_kN_per_m2": 1.5},
    {"load_type": "imposed", "value_kN_per_m2": 2.5},
]
OFFICE_EDITED = [
    {"load_type": "superimposed_dead", "value_kN_per_m2": 1.5},
    {"load_type": "imposed", "value_kN_per_m2": 3},
]

# (name, method, route under /api/v1, body, expected status); "settings-*" bodies are built
# from the current settings when recorded.
_EDITS: list[tuple[str, str, str, Any, int]] = [
    (
        "types-sdl",
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "superimposed_dead", "imposed"]},
        200,
    ),
    (
        "area-office",
        "POST",
        "commands",
        {
            "type": "add_area_loads",
            "slab_ids": ["S1", "S2"],
            "load_type": "imposed",
            "value_kN_per_m2": 2.5,
            "description": "Office",
        },
        200,
    ),
    (
        "types-untick-imposed",
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "superimposed_dead"]},
        422,
    ),
    (
        "line-wall-a",
        "POST",
        "commands",
        {
            "type": "add_line_loads",
            "target_ids": ["B1"],
            "load_type": "superimposed_dead",
            "wall": WALL_A,
            "description": "",
        },
        200,
    ),
    (
        "line-wall-b",
        "POST",
        "commands",
        {
            "type": "add_line_loads",
            "target_ids": ["B4"],
            "load_type": "superimposed_dead",
            "wall": WALL_B,
            "description": "Blockwork",
        },
        200,
    ),
    (
        "line-value",
        "POST",
        "commands",
        {
            "type": "add_line_loads",
            "target_ids": ["B2"],
            "load_type": "imposed",
            "value_kN_per_m": 5,
            "description": "Plant",
        },
        200,
    ),
    (
        "point-beam",
        "POST",
        "commands",
        {
            "type": "add_point_load",
            "target_id": "B1",
            "load_type": "imposed",
            "value_kN": 25,
            "position": 2000,
            "description": "",
        },
        200,
    ),
    (
        "point-beam-past-end",
        "POST",
        "commands",
        {
            "type": "add_point_load",
            "target_id": "B1",
            "load_type": "imposed",
            "value_kN": 25,
            "position": 7000,
            "description": "",
        },
        422,
    ),
    (
        "point-column",
        "POST",
        "commands",
        {
            "type": "add_point_load",
            "target_id": "C2",
            "load_type": "dead",
            "value_kN": 40,
            "storey_id": "S1",
            "description": "",
        },
        200,
    ),
    ("edit-value", "POST", "commands", {"type": "edit_loads", "ids": ["L1"], "value": 3}, 200),
    (
        "edit-description",
        "POST",
        "commands",
        {"type": "edit_loads", "ids": ["L1"], "description": "Storage"},
        200,
    ),
    ("delete-load", "POST", "commands", {"type": "delete_loads", "ids": ["L6"]}, 200),
    ("undo-delete", "POST", "undo", None, 200),
    ("settings-unit-weight", "POST", "project/settings", 23.5, 200),
    ("settings-code-default", "POST", "project/settings", None, 200),
    ("settings-reduction-off", "POST", "project/settings", {"imposed_load_reduction": False}, 200),
    ("settings-reduction-on", "POST", "project/settings", {"imposed_load_reduction": True}, 200),
    (
        "preset-add",
        "POST",
        "commands",
        {"type": "add_preset", "name": "Office floor", "items": OFFICE},
        200,
    ),
    (
        "preset-apply",
        "POST",
        "commands",
        {"type": "apply_preset", "id": "LP1", "slab_ids": ["S1", "S2"]},
        200,
    ),
    (
        "preset-edit",
        "POST",
        "commands",
        {"type": "edit_preset", "id": "LP1", "name": "Office floor", "items": OFFICE_EDITED},
        200,
    ),
    (
        "preset-reapply-preview",
        "POST",
        "commands",
        {"type": "reapply_preset", "id": "LP1", "dry_run": True},
        200,
    ),
    (
        "preset-reapply",
        "POST",
        "commands",
        {"type": "reapply_preset", "id": "LP1", "dry_run": False},
        200,
    ),
    ("preset-delete", "POST", "commands", {"type": "delete_preset", "id": "LP1"}, 200),
]

_SETUP: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("c1", "POST", "commands", _column(0, 0), 200),
    ("c2", "POST", "commands", _column(6000, 0), 200),
    ("b1", "POST", "commands", _beam(0, 0, 6000, 0), 200),
    ("b2", "POST", "commands", _beam(6000, 0, 6000, 4500), 200),
    ("b3", "POST", "commands", _beam(0, 0, 0, 4500), 200),
    ("b4", "POST", "commands", _beam(0, 4500, 6000, 4500), 200),
    ("b5", "POST", "commands", _beam(6000, 0, 12000, 0), 200),
    ("b6", "POST", "commands", _beam(12000, 0, 12000, 4500), 200),
    ("b7", "POST", "commands", _beam(6000, 4500, 12000, 4500), 200),
    (
        "s1",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 3000, "y_mm": 2000}},
        200,
    ),
    (
        "s2",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 9000, "y_mm": 2000}},
        200,
    ),
    ("load", "GET", "project/grids-storeys", None, 200),
]


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    path = tmp_path / "job.mtsd"
    created = client.post("/api/v1/project/create", json={"path": str(path)}, headers=headers)
    assert created.status_code == 200
    session: list[dict[str, Any]] = []

    def step(name: str, method: str, route: str, body: Any, status: int) -> Any:
        if route == "project/settings":
            settings = client.get("/api/v1/project/current", headers=headers).json()["project"][
                "settings"
            ]
            changes = body if isinstance(body, dict) else {"concrete_unit_weight_kN_per_m3": body}
            body = {"settings": {**settings, **changes}}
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

    def reads(after: str) -> None:
        step(f"loads-after-{after}", "GET", "project/loads", None, 200)
        step(f"combinations-after-{after}", "GET", "project/loads/combinations", None, 200)

    for setup in _SETUP:
        step(*setup)
    reads("load")
    for edit in _EDITS:
        step(*edit)
        if edit[4] == 200:
            reads(edit[0])
    client.post("/api/v1/project/close", headers=headers)
    return session


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    session = _record(tmp_path)
    by_name = {s["name"]: s["response"] for s in session}
    assert [x["target_id"] for x in by_name["loads-after-area-office"]["loads"]] == ["S1", "S2"]
    assert (
        by_name["types-untick-imposed"]["detail"] == "Imposed is used by 2 loads; delete them first"
    )
    wall_a = by_name["loads-after-line-wall-a"]["loads"][2]
    assert (wall_a["value_text"], wall_a["description"]) == (
        "13.5",
        "Wall 3000 mm × 225 mm × 20 kN/m³",
    )
    wall_b = by_name["loads-after-line-wall-b"]["loads"][3]
    assert wall_b["value"] == 8.64 or abs(wall_b["value"] - 8.64) < 1e-9
    assert "past the end of B1" in by_name["point-beam-past-end"]["detail"]
    column = by_name["loads-after-point-column"]["loads"][-1]
    assert (column["target_id"], column["storey_id"], column["value_text"]) == ("C2", "S1", "40.0")
    edited = by_name["loads-after-edit-description"]["loads"][0]
    assert (edited["value_text"], edited["description"]) == ("3.00", "Storage")
    assert len(by_name["loads-after-delete-load"]["loads"]) == 6  # L6 gone
    assert len(by_name["loads-after-undo-delete"]["loads"]) == 7
    weights = [
        (
            by_name[f"combinations-after-{n}"]["concrete_unit_weight_kN_per_m3"],
            by_name[f"combinations-after-{n}"]["concrete_unit_weight_is_default"],
        )
        for n in ("settings-unit-weight", "settings-code-default")
    ]
    assert weights == [(23.5, False), (24, True)]
    reduction = [
        by_name[n]["project"]["settings"]["imposed_load_reduction"]
        for n in ("settings-code-default", "settings-reduction-off", "settings-reduction-on")
    ]
    assert reduction == [True, False, True]
    applied = by_name["loads-after-preset-apply"]["presets"][0]
    assert (applied["used_by"], [i["value_text"] for i in applied["items"]]) == (
        ["S1", "S2"],
        ["1.50", "2.50"],
    )
    preview = by_name["preset-reapply-preview"]["preset_preview"]
    assert (preview["slabs"], preview["added"]) == (["S1", "S2"], 4)
    reapplied = by_name["loads-after-preset-reapply"]["loads"]
    assert {
        x["value_text"]
        for x in reapplied
        if x["preset_id"] == "LP1" and x["load_type"] == "imposed"
    } == {"3.00"}
    assert by_name["loads-after-preset-delete"]["presets"] == []


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
