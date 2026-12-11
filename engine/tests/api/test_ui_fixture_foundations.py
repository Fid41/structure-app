"""Recorded foundations and soils session for the UI tests (spec 10 step 4).

The Soils page and the Foundation tool tests replay these engine responses: every request
is what the UI sends (soil forms send every field, null when empty; the Foundation tool
sends the selected supports, the type and the soil; a soil cell edit sends only the
changed field), every response is the engine's, with
the file path and times made fixed.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_foundations.py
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

FIXTURE = FIXTURES / "foundations-session.json"

_LINES = [
    {"label": "A", "axis": "x", "offset": 0},
    {"label": "B", "axis": "x", "spacing": 6000},
    {"label": "C", "axis": "x", "spacing": 6000},
    {"label": "1", "axis": "y", "offset": 0},
    {"label": "2", "axis": "y", "spacing": 4500},
]
_GRID = {"grid_type": "orthogonal", "origin_x": 0, "origin_y": 0, "angle_deg": 0}


def _column(x_mm: float, y_mm: float, storey_from: str, storey_to: str) -> dict[str, Any]:
    return {
        "type": "add_column",
        "at": {"x_mm": x_mm, "y_mm": y_mm},
        "storey_from": storey_from,
        "storey_to": storey_to,
    }


def _soil(name: str, bearing: float, weight: float, **depths: float | None) -> dict[str, Any]:
    """A soil form as the Soils page sends it: every field, null when empty."""
    return {
        "type": "add_soil",
        "name": name,
        "bearing_capacity_kPa": bearing,
        "unit_weight_kN_per_m3": weight,
        "founding_depth": depths.get("founding_depth"),
        "groundwater_depth": depths.get("groundwater_depth"),
        "allowable_basis": "gross",
    }


def _foundation(kind: str, supports: list[str], soil: str = "SP1") -> dict[str, Any]:
    return {
        "type": "add_foundation",
        "foundation_type": kind,
        "supports": supports,
        "soil_ref": soil,
    }


def _edit(soil_id: str, **fields: Any) -> dict[str, Any]:
    """A Soils page cell edit: only the changed field (null when a depth is cleared)."""
    return {"type": "edit_soil", "id": soil_id, **fields}


def _set(ids: list[str], field: str, value: Any) -> dict[str, Any]:
    return {"type": "set_property", "ids": ids, "field": field, "value": value}


def _delete(ids: list[str], dry_run: bool = False) -> dict[str, Any]:
    return {"type": "delete_elements", "ids": ids, "dry_run": dry_run}


_WALL = {
    "type": "add_wall",
    "storey_from": "S1",
    "storey_to": "S2",
    "points": [{"x_mm": 6000, "y_mm": 4500}, {"x_mm": 12000, "y_mm": 4500}],
    "is_core": False,
}

# (name, method, route under /api/v1, body, expected status)
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID | {"lines": _LINES}, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("column-a1", "POST", "commands", _column(0, 0, "S1", "S2"), 200),
    ("column-b1", "POST", "commands", _column(6000, 0, "S1", "S2"), 200),
    ("column-c1", "POST", "commands", _column(12000, 0, "S1", "S2"), 200),
    ("column-a2-upper", "POST", "commands", _column(0, 4500, "S2", "S2"), 200),
    ("wall-b2-c2", "POST", "commands", _WALL, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    # one soil: the Foundation tool preselects it
    ("soil-add", "POST", "commands", _soil("Laterite", 150, 19, founding_depth=1200), 200),
    ("pad-c1", "POST", "commands", _foundation("pad", ["C1"]), 200),
    # Ctrl+A picks only the columns without a foundation
    ("pads-rest", "POST", "commands", _foundation("pad", ["C2", "C3"]), 200),
    ("pads-rest-undo", "POST", "undo", None, 200),
    ("pad-c1-undo", "POST", "undo", None, 200),
    # Soils page: add sends every field; edit sends only the changed field
    ("soil-add-sand", "POST", "commands", _soil("Dense sand", 200, 18), 200),
    ("soil-edit", "POST", "commands", _edit("SP1", groundwater_depth=800), 200),
    ("soil-edit-name", "POST", "commands", _edit("SP1", name="Red laterite"), 200),
    ("soil-clear-groundwater", "POST", "commands", _edit("SP1", groundwater_depth=None), 200),
    ("soil-bad", "POST", "commands", _soil("Clay", 100, 18, founding_depth=1200.5), 422),
    ("soil-add-clay", "POST", "commands", _soil("Clay", 100, 18), 200),
    ("soil-delete-clay", "POST", "commands", {"type": "delete_soil", "id": "SP3"}, 200),
    # Foundation tool
    ("combined-c1-c2", "POST", "commands", _foundation("combined", ["C1", "C2"]), 200),
    ("pad-c3", "POST", "commands", _foundation("pad", ["C3"]), 200),
    ("strip-w1", "POST", "commands", _foundation("strip", ["W1"], "SP2"), 200),
    ("combined-bad", "POST", "commands", _foundation("combined", ["C3"]), 422),
    # Properties
    ("props-soil-multi", "POST", "commands", _set(["F1", "F2"], "soil_ref", "SP2"), 200),
    ("props-type-bad", "POST", "commands", _set(["F2"], "foundation_type", "combined"), 422),
    ("props-undo", "POST", "undo", None, 200),
    ("soil-delete-used", "POST", "commands", {"type": "delete_soil", "id": "SP1"}, 422),
    ("delete-preview", "POST", "commands", _delete(["F3"], dry_run=True), 200),
    ("delete-f3", "POST", "commands", _delete(["F3"]), 200),
    ("delete-undo", "POST", "undo", None, 200),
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
    assert by_name["pad-c1"]["history"]["undo_label"] == "Add foundation F1"
    assert by_name["pads-rest"]["created"] == ["F2", "F3"]
    assert by_name["pads-rest"]["history"]["undo_label"] == "Add 2 pads (F2, F3)"
    assert [f["supports"] for f in by_name["pads-rest"]["view"]["foundations"]] == [
        ["C1"],
        ["C2"],
        ["C3"],
    ]
    assert by_name["pad-c1-undo"]["view"]["foundations"] == []

    def sp1(name: str) -> dict[str, Any]:
        soil: dict[str, Any] = by_name[name]["view"]["soils"][0]
        return soil

    assert (sp1("soil-edit")["groundwater_depth_text"], sp1("soil-edit")["name"]) == (
        "800",
        "Laterite",
    )
    named = sp1("soil-edit-name")
    assert (named["name"], named["groundwater_depth_text"], named["founding_level_text"]) == (
        "Red laterite",
        "800",
        "\N{MINUS SIGN}1.200",
    )
    assert sp1("soil-clear-groundwater")["groundwater_depth_text"] is None
    assert "1200.5 mm: use whole millimetres" in by_name["soil-bad"]["detail"]
    assert [s["id"] for s in by_name["soil-delete-clay"]["view"]["soils"]] == ["SP1", "SP2"]
    view = by_name["strip-w1"]["view"]
    assert [
        (f["id"], f["type_text"], f["supports"], f["soil_text"]) for f in view["foundations"]
    ] == [
        ("F1", "combined", ["C1", "C2"], "Red laterite"),
        ("F2", "pad", ["C3"], "Red laterite"),
        ("F3", "strip", ["W1"], "Dense sand"),
    ]
    assert {f["storey_id"] for f in view["foundations"]} == {"S1"}
    assert by_name["combined-bad"]["detail"] == (
        "F4: a combined footing sits under two columns (got 1: C3)"
    )
    assert by_name["props-type-bad"]["detail"] == (
        "F2: a combined footing sits under two columns (got 1: C3)"
    )
    assert by_name["props-undo"]["history"]["redo_label"] == "Edit 2 elements: soil_ref"
    assert by_name["soil-delete-used"]["detail"] == "soil SP1 is used by F1, F2; change them first"
    assert by_name["delete-preview"]["preview"]["elements"] == ["F3"]
    assert [f["id"] for f in by_name["delete-undo"]["view"]["foundations"]] == ["F1", "F2", "F3"]


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
