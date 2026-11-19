"""Recorded underlay session for the UI tests (spec 11 step 2b).

The import dialog test replays these engine responses: inspect jobs for the sample DXF
(and one without units) with their finished state, its preview geometry, the import, a
refused second import, the drawing geometry, a rotation edit, layer and opacity view
changes, undo, remove and undo. The DXF path is recorded as `FIXED_DXF_PATH` (the UI
test's file bridge returns it).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_underlay.py
"""

import json
import os
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES
from .underlay_samples import write_plan_dxf

FIXTURE = FIXTURES / "underlay-session.json"
FIXED_DXF_PATH = "C:/drawings/plan.dxf"
FIXED_NO_UNITS_PATH = "C:/drawings/nounits.dxf"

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


def _import(inspection_id: str, storeys: list[str]) -> dict[str, Any]:
    """As the dialog sends it: base point clicked on the drawing, intersection A/1."""
    return {
        "inspection_id": inspection_id,
        "storey_ids": storeys,
        "base_point": {"x_mm": 1000, "y_mm": 500},
        "target": {"x_mm": 0, "y_mm": 0},
        "rotation_deg": 30,
        "hidden_layers": ["Hidden"],
        "replace": False,
    }


# (name, method, route under /api/v1, body, expected status); paths are placeholders here
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("inspect", "POST", "project/underlays/inspect", {"path": FIXED_DXF_PATH}, 202),
    ("inspect-done", "GET", "project/underlays/inspect/J1", None, 200),
    ("inspect-geometry", "GET", "project/underlays/inspections/I1/geometry", None, 200),
    ("inspect-no-units", "POST", "project/underlays/inspect", {"path": FIXED_NO_UNITS_PATH}, 202),
    ("inspect-no-units-done", "GET", "project/underlays/inspect/J2", None, 200),
    # the units are chosen on the held drawing: no second read, same job
    ("inspect-no-units-mm", "POST", "project/underlays/inspect/J2/units", {"units": "mm"}, 200),
    ("inspect-no-units-mm-done", "GET", "project/underlays/inspect/J2", None, 200),
    ("import", "POST", "project/underlays", _import("I1", ["S1", "S2"]), 200),
    ("import-again", "POST", "project/underlays", _import("I2", ["S1"]), 422),
    ("drawing-geometry", "GET", "project/underlays/drawings/D1/geometry", None, 200),
    ("rotate", "PUT", "project/underlays/U1", {"rotation_deg": 45}, 200),
    (
        "hide-layers",
        "POST",
        "project/underlays/U1/view",
        {"hidden_layers": ["A-DOOR", "Hidden"]},
        200,
    ),
    ("opacity", "POST", "project/underlays/U1/view", {"opacity_percent": 60}, 200),
    ("rotate-undo", "POST", "undo", None, 200),
    ("remove", "DELETE", "project/underlays/U2", None, 200),
    ("remove-undo", "POST", "undo", None, 200),
]


FIXED_MEMORY_TEXT = "0.1 GB"  # the reader's measured memory depends on the machine


def _swap(value: Any, swaps: dict[str, str]) -> Any:
    if isinstance(value, str):
        return swaps.get(value, value)
    if isinstance(value, list):
        return [_swap(v, swaps) for v in value]
    if isinstance(value, dict):
        return {
            k: FIXED_MEMORY_TEXT if k == "memory_text" and v is not None else _swap(v, swaps)
            for k, v in value.items()
        }
    return value


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    plan = write_plan_dxf(tmp_path / "plan.dxf")
    no_units = write_plan_dxf(tmp_path / "nounits.dxf", insunits=None)
    to_real = {FIXED_DXF_PATH: str(plan), FIXED_NO_UNITS_PATH: str(no_units)}
    to_fixed = {real: fixed for fixed, real in to_real.items()}
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    created = client.post(
        "/api/v1/project/create", json={"path": str(tmp_path / "job.mtsd")}, headers=headers
    )
    assert created.status_code == 200
    session = []
    for name, method, route, body, status in STEPS:
        response = client.request(
            method, f"/api/v1/{route}", json=_swap(body, to_real), headers=headers
        )
        while name.endswith("-done") and response.json()["state"] == "running":
            time.sleep(0.01)  # recorded once the job has finished, as the dialog polls
            response = client.request(method, f"/api/v1/{route}", headers=headers)
        assert response.status_code == status, (name, response.text)
        session.append(
            {
                "name": name,
                "method": method,
                "route": f"/api/v1/{route}",
                "body": body,
                "status": response.status_code,
                "response": _fixed(_swap(response.json(), to_fixed)),
            }
        )
    client.post("/api/v1/project/close", headers=headers)
    return session


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {step["name"]: step["response"] for step in _record(tmp_path)}
    assert (by_name["inspect"]["job_id"], by_name["inspect"]["state"]) == ("J1", "running")
    assert by_name["inspect"]["phase"] == "starting"
    done = by_name["inspect-done"]
    assert (done["state"], done["inspection"]["units"]) == ("done", "mm")
    assert done["inspection"]["source_path"] == FIXED_DXF_PATH
    assert by_name["inspect-no-units-done"]["state"] == "needs_units"
    assert by_name["inspect-no-units-mm-done"]["inspection"]["inspection_id"] == "I2"
    assert by_name["import"]["history"]["undo_label"] == "Import underlay plan.dxf to Ground, First"
    u1 = by_name["import"]["view"]["underlays"][0]
    assert (u1["target_label"], u1["rotation_text"], u1["opacity_percent"]) == (
        "A/1",
        "30.000°",
        40,
    )
    assert by_name["import-again"]["detail"] == (
        "Ground already has an underlay (plan.dxf); replace it to import another"
    )
    assert by_name["drawing-geometry"] == by_name["inspect-geometry"]
    assert by_name["rotate"]["view"]["underlays"][0]["rotation_text"] == "45.000°"
    hidden = by_name["hide-layers"]["view"]["underlays"][0]["layers"]
    assert [x["name"] for x in hidden if not x["shown"]] == ["A-DOOR", "Hidden"]
    assert by_name["hide-layers"]["history"]["undo_label"] == "Edit underlay U1 (Ground)"
    assert by_name["opacity"]["view"]["underlays"][0]["opacity_percent"] == 60
    undone = by_name["rotate-undo"]["view"]["underlays"][0]
    assert undone["rotation_text"] == "30.000°" and undone["opacity_percent"] == 60
    assert by_name["remove"]["history"]["undo_label"] == "Remove underlay U2 (First)"
    assert [u["id"] for u in by_name["remove-undo"]["view"]["underlays"]] == ["U1", "U2"]


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
