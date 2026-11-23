"""Recorded underlay session for the import dialog tests (spec 11 step 2b-2).

The dialog test replays these engine responses, exactly as the dialog sends them: an
inspect cancelled at once, a DWG refused, the plan inspected and polled until done, its
preview geometry, the import onto Ground (base point a snapped vertex in geometry units,
intersection A/1, 30°, opacity 40 %), a file without units inspected, its units chosen on
the held job (no second read), a replace onto Ground and First, the drawing geometry for the edit
view, an edit of the rotation, a layer change, an opacity change, hiding and showing it
(U / explorer eye, step 3a) and a remove. The replace
is at 60 % opacity. The DXF paths are recorded as
placeholders (the UI test's file bridge returns them).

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


FIXED_DWG_PATH = "C:/drawings/plan.dwg"


def _import(
    inspection_id: str,
    storeys: list[str],
    vertex: tuple[int, int],
    target: tuple[float, float],
    rotation_deg: float,
    replace: bool,
    opacity_percent: int,
) -> dict[str, Any]:
    """As the dialog sends it: the snapped vertex in geometry units, an intersection."""
    return {
        "inspection_id": inspection_id,
        "storey_ids": storeys,
        "base_point": {"geometry_x": vertex[0], "geometry_y": vertex[1]},
        "target": {"x_mm": target[0], "y_mm": target[1]},
        "rotation_deg": rotation_deg,
        "hidden_layers": ["Hidden"],
        "opacity_percent": opacity_percent,
        "replace": replace,
    }


INSPECT = "project/underlays/inspect"
# (name, method, route under /api/v1, body, expected status); paths are placeholders here
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("cancel-start", "POST", INSPECT, {"path": FIXED_DXF_PATH}, 202),
    ("cancel", "POST", f"{INSPECT}/J1/cancel", None, 200),
    ("dwg", "POST", INSPECT, {"path": FIXED_DWG_PATH}, 422),
    ("inspect", "POST", INSPECT, {"path": FIXED_DXF_PATH}, 202),
    ("inspect-done", "GET", f"{INSPECT}/J2", None, 200),
    ("inspect-geometry", "GET", "project/underlays/inspections/I1/geometry", None, 200),
    # door line end (1000, 0) mm = (10000, 0) geometry units, on A/1, 30°
    (
        "import",
        "POST",
        "project/underlays",
        _import("I1", ["S1"], (10000, 0), (0, 0), 30, False, 40),
        200,
    ),
    # the plan draws the imported underlay (step 3a)
    ("plan-geometry", "GET", "project/underlays/drawings/D1/geometry", None, 200),
    ("no-units", "POST", INSPECT, {"path": FIXED_NO_UNITS_PATH}, 202),
    ("no-units-done", "GET", f"{INSPECT}/J3", None, 200),
    # the units are chosen on the held drawing: no second read, same job
    ("no-units-mm", "POST", f"{INSPECT}/J3/units", {"units": "mm"}, 200),
    ("no-units-mm-done", "GET", f"{INSPECT}/J3", None, 200),
    ("no-units-geometry", "GET", "project/underlays/inspections/I2/geometry", None, 200),
    # outline corner (0, 0) on B/2, onto Ground (replacing) and First
    (
        "replace",
        "POST",
        "project/underlays",
        _import("I2", ["S1", "S2"], (0, 0), (6000, 4500), 0, True, 60),
        200,
    ),
    ("drawing-geometry", "GET", "project/underlays/drawings/D2/geometry", None, 200),
    # a column placed on an underlay vertex (door line end, world (7000, 5400) mm, step 3b)
    (
        "column-on-vertex",
        "POST",
        "commands",
        {"type": "add_column", "at": {"x_mm": 7000, "y_mm": 5400}, "storey_from": "S1"},
        200,
    ),
    ("rotate", "PUT", "project/underlays/U1", {"rotation_deg": 45}, 200),
    ("layers", "POST", "project/underlays/U1/view", {"hidden_layers": ["A-DOOR", "Hidden"]}, 200),
    ("opacity", "POST", "project/underlays/U1/view", {"opacity_percent": 70}, 200),
    ("hide", "POST", "project/underlays/U1/view", {"visible": False}, 200),
    ("show", "POST", "project/underlays/U1/view", {"visible": True}, 200),
    ("remove", "DELETE", "project/underlays/U2", None, 200),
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
    dwg = tmp_path / "plan.dwg"
    dwg.write_bytes(b"AC1032" + b"\0" * 64)
    to_real = {
        FIXED_DXF_PATH: str(plan),
        FIXED_NO_UNITS_PATH: str(no_units),
        FIXED_DWG_PATH: str(dwg),
    }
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
    assert by_name["cancel-start"]["state"] == "running"
    assert by_name["cancel"]["state"] == "cancelled"
    assert by_name["dwg"]["detail"] == (
        "plan.dwg is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD"
    )
    assert (by_name["inspect"]["job_id"], by_name["inspect"]["phase"]) == ("J2", "starting")
    done = by_name["inspect-done"]
    assert (done["state"], done["can_change_units"]) == ("done", True)
    assert (done["inspection"]["units"], done["inspection"]["units_warning"]) == ("mm", None)
    imported = by_name["import"]
    assert imported["history"]["undo_label"] == "Import underlay plan.dxf to Ground"
    (u1,) = imported["view"]["underlays"]
    assert u1["base_point"] == {"x_mm": 1000, "y_mm": 0}
    assert (u1["target_label"], u1["rotation_text"]) == ("A/1", "30.000°")
    assert u1["opacity_percent"] == 40
    assert by_name["no-units-done"]["state"] == "needs_units"
    assert by_name["no-units-mm"]["phase"] == "processing"
    assert by_name["no-units-mm-done"]["inspection"]["inspection_id"] == "I2"
    replaced = by_name["replace"]["view"]["underlays"]
    assert [(u["id"], u["storey_id"], u["drawing_id"], u["target_label"]) for u in replaced] == [
        ("U1", "S1", "D2", "B/2"),
        ("U2", "S2", "D2", "B/2"),
    ]
    assert [u["opacity_percent"] for u in replaced] == [60, 60]
    assert by_name["drawing-geometry"] == by_name["no-units-geometry"]
    assert by_name["plan-geometry"] == by_name["inspect-geometry"]
    assert by_name["rotate"]["history"]["undo_label"] == "Edit underlay U1 (Ground)"
    hidden = by_name["layers"]["view"]["underlays"][0]["layers"]
    assert [x["name"] for x in hidden if not x["shown"]] == ["A-DOOR", "Hidden"]
    assert by_name["opacity"]["view"]["underlays"][0]["opacity_percent"] == 70
    assert by_name["opacity"]["history"] == by_name["layers"]["history"]  # not in undo
    column = by_name["column-on-vertex"]["project"]
    (node,) = [n for n in column["nodes"] if (n["x_mm"], n["y_mm"]) == (7000, 5400)]
    assert node["grid_lines"] == []  # off every grid; nothing links it to the underlay
    assert by_name["hide"]["view"]["underlays"][0]["visible"] is False
    assert by_name["show"]["view"]["underlays"][0]["visible"] is True
    assert by_name["show"]["history"] == by_name["layers"]["history"]  # not in undo
    assert by_name["remove"]["history"]["undo_label"] == "Remove underlay U2 (First)"


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
