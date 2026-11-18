"""Recorded placement session for the UI tests (spec 10 step 2b).

The canvas tests replay these engine responses: every request is what the canvas sends
for a click (snapped points as world mm {x_mm, y_mm}, a beam end snapped as {node}), and
every response is the engine's, with the file path and times made fixed. Requests are
unique, so the replay can match them exactly.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_placement.py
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

FIXTURE = FIXTURES / "placement-session.json"

_LINES = [
    {"label": "A", "axis": "x", "offset": 0},
    {"label": "B", "axis": "x", "spacing": 6000},
    {"label": "C", "axis": "x", "spacing": 6000},
    {"label": "1", "axis": "y", "offset": 0},
    {"label": "2", "axis": "y", "spacing": 4500},
]
_GRID = {"grid_type": "orthogonal", "origin_x": 0, "origin_y": 0, "angle_deg": 0}


def _beam(storey: str, start: dict[str, Any], end: dict[str, Any]) -> dict[str, Any]:
    return {"type": "add_beam", "storey_id": storey, "start": start, "end": end}


_C2 = {"x_mm": 12000, "y_mm": 4500}
_B2 = {"x_mm": 6000, "y_mm": 4500}


def _free(x_mm: float, y_mm: float, length: float, along: str) -> dict[str, Any]:
    """A free end as the canvas sends it: toward the cursor snap, along a shared grid line."""
    return {
        "toward_x_mm": x_mm,
        "toward_y_mm": y_mm,
        "length": length,
        "along": {"grid_id": "G1", "label": along},
    }


_FLANGE = {"bf_mm": 900, "hf_mm": 150, "flange_kind": "T"}


def _delete(ids: list[str], dry_run: bool = False) -> dict[str, Any]:
    return {"type": "delete_elements", "ids": ids, "dry_run": dry_run}  # as the UI sends it


def _wall(*points: dict[str, Any], storey_to: str = "S1", core: bool = False) -> dict[str, Any]:
    """A wall as the canvas sends it (spec 10 step 3b): storey range and core flag always."""
    return {
        "type": "add_wall",
        "storey_from": "S1",
        "storey_to": storey_to,
        "points": list(points),
        "is_core": core,
    }


def _cant_slab(support: str, toward_x_mm: float, toward_y_mm: float) -> dict[str, Any]:
    return {
        "type": "add_cantilever_slab",
        "storey_id": "S1",
        "support": support,
        "projection": 1500,
        "toward_x_mm": toward_x_mm,
        "toward_y_mm": toward_y_mm,
    }


def _set(ids: list[str], field: str, value: Any) -> dict[str, Any]:
    return {"type": "set_property", "ids": ids, "field": field, "value": value}


def _column(at: dict[str, Any], storey_from: str, storey_to: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"type": "add_column", "at": at, "storey_from": storey_from}
    if storey_to is not None:
        body["storey_to"] = storey_to
    return body


# (name, method, route under /api/v1, body, expected status)
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID | {"lines": _LINES}, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    # Column tool: intersection A/1; C/1 spanning both storeys; a point on line A.
    ("column-a1", "POST", "commands", _column({"x_mm": 0, "y_mm": 0}, "S1"), 200),
    ("column-c1", "POST", "commands", _column({"x_mm": 12000, "y_mm": 0}, "S1", "S2"), 200),
    ("column-on-a", "POST", "commands", _column({"x_mm": 0, "y_mm": 2000}, "S1"), 200),
    # Beam tool, chain on: A/1 → B/1 → C/1 → C/2.
    (
        "beam-a1-b1",
        "POST",
        "commands",
        _beam("S1", {"x_mm": 0, "y_mm": 0}, {"x_mm": 6000, "y_mm": 0}),
        200,
    ),
    (
        "beam-b1-c1",
        "POST",
        "commands",
        _beam("S1", {"x_mm": 6000, "y_mm": 0}, {"x_mm": 12000, "y_mm": 0}),
        200,
    ),
    (
        "beam-c1-c2",
        "POST",
        "commands",
        _beam("S1", {"x_mm": 12000, "y_mm": 0}, {"x_mm": 12000, "y_mm": 4500}),
        200,
    ),
    # A beam ending on a grid line, then one starting from that beam end (endpoint snap).
    (
        "beam-a2-mid",
        "POST",
        "commands",
        _beam("S1", {"x_mm": 0, "y_mm": 4500}, {"x_mm": 3000, "y_mm": 4500}),
        200,
    ),
    (
        "beam-from-end",
        "POST",
        "commands",
        _beam("S1", {"node": "N7"}, {"x_mm": 6000, "y_mm": 4500}),
        200,
    ),
    # The first beam again, drawn the other way: refused, naming B1.
    (
        "beam-duplicate",
        "POST",
        "commands",
        _beam("S1", {"x_mm": 6000, "y_mm": 0}, {"x_mm": 0, "y_mm": 0}),
        422,
    ),
    # A beam on the first storey (drawn only there).
    (
        "beam-first",
        "POST",
        "commands",
        _beam("S2", {"x_mm": 0, "y_mm": 0}, {"x_mm": 0, "y_mm": 4500}),
        200,
    ),
    ("rotate-c1", "POST", "commands", {"type": "rotate_columns", "ids": ["C1"]}, 200),
    ("undo", "POST", "undo", None, 200),
    ("redo", "POST", "redo", None, 200),
    # Properties panel (step 2c-1): one field on the selected elements, on Enter or blur.
    ("props-c1-b", "POST", "commands", _set(["C1"], "b_mm", 300), 200),
    ("props-multi-h", "POST", "commands", _set(["C1", "C3"], "h_mm", 400), 200),
    ("props-c1-angle", "POST", "commands", _set(["C1"], "angle_deg", 45), 200),
    ("props-c2-storey-to", "POST", "commands", _set(["C2"], "storey_to", "S1"), 200),
    ("props-b1-flange", "POST", "commands", _set(["B1"], "flange", _FLANGE), 200),
    ("props-bad-b", "POST", "commands", _set(["C3"], "b_mm", 230.5), 422),
    ("props-undo", "POST", "undo", None, 200),
    # Delete (step 2c-2): walls on lines A and B close bay A-B with B1, B4, B5 (a slab needs a
    # closed panel, unit 3.7); a slab placed inside it, then B1 deleted with a dry run first;
    # one undo restores both. The walls go again before the cantilever steps.
    ("wall-a", "POST", "commands", _wall({"x_mm": 0, "y_mm": 0}, {"x_mm": 0, "y_mm": 4500}), 200),
    (
        "wall-b",
        "POST",
        "commands",
        _wall({"x_mm": 6000, "y_mm": 0}, {"x_mm": 6000, "y_mm": 4500}),
        200,
    ),
    (
        "slab-on-b1",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 3000, "y_mm": 2000}},
        200,
    ),
    ("delete-preview", "POST", "commands", _delete(["B1"], dry_run=True), 200),
    ("delete-b1", "POST", "commands", _delete(["B1"]), 200),
    ("delete-undo", "POST", "undo", None, 200),
    ("walls-delete", "POST", "commands", _delete(["W1", "W2"]), 200),
    # Cantilevers (step 2d): from C/2 along line C (in line with B3), Tab + 1500; one from
    # B/2 up line B (perpendicular to B5, no column) refused; delete preview warns; undo.
    ("cant-c2", "POST", "commands", _beam("S1", _C2, _free(12000, 5200, 1500, "C")), 200),
    ("cant-lone", "POST", "commands", _beam("S1", _B2, _free(6000, 5200, 1000, "B")), 422),
    ("cant-delete-preview", "POST", "commands", _delete(["B3"], dry_run=True), 200),
    ("cant-undo", "POST", "undo", None, 200),
    # Slabs and walls (spec 10 step 3b): a core wall C/2 → B/2 → B/1 over both storeys closes
    # bay B-C with B2 and B3; a slab by a point inside; property edits; undo.
    (
        "wall-core",
        "POST",
        "commands",
        _wall(
            {"x_mm": 12000, "y_mm": 4500},
            {"x_mm": 6000, "y_mm": 4500},
            {"x_mm": 6000, "y_mm": 0},
            storey_to="S2",
            core=True,
        ),
        200,
    ),
    (
        "slab-bc",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 9000, "y_mm": 2000}},
        200,
    ),
    ("slab-type", "POST", "commands", _set(["S1"], "slab_type", "one_way"), 200),
    ("slab-type-bad", "POST", "commands", _set(["S1"], "slab_type", "irregular"), 422),
    ("slab-wall-thickness", "POST", "commands", _set(["S1", "W1"], "thickness_mm", 250), 200),
    ("wall-core-off", "POST", "commands", _set(["W1"], "is_core", False), 200),
    ("slab-wall-undo", "POST", "undo", None, 200),
    # Cantilever slabs (spec 10 step 3c): refused off B1 (no slab behind it), placed off B2
    # (S1 behind it), edited, thickness with S1, the back slab's delete warning, undo.
    ("cant-slab-bad", "POST", "commands", _cant_slab("B1", 3000, -100), 422),
    ("cant-slab", "POST", "commands", _cant_slab("B2", 9000, -100), 200),
    (
        "cant-slab-projection",
        "POST",
        "commands",
        _set(["S2"], "cantilever", {"projection_mm": 1200, "side": "right"}),
        200,
    ),
    ("cant-slab-thickness", "POST", "commands", _set(["S1", "S2"], "thickness_mm", 175), 200),
    ("cant-slab-delete-preview", "POST", "commands", _delete(["S1"], dry_run=True), 200),
    ("cant-slab-beam-preview", "POST", "commands", _delete(["B2"], dry_run=True), 200),
    ("cant-slab-undo", "POST", "undo", None, 200),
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
    assert by_name["beam-from-end"]["view"]["beams"][-1]["start_node"] == "N7"
    assert by_name["beam-duplicate"]["detail"] == (
        "B6 duplicates B1: same nodes N1-N4 on storey S1"
    )
    view = by_name["redo"]["view"]
    assert [(c["id"], c["storey_ids"], c["angle_deg"]) for c in view["columns"]] == [
        ("C1", ["S1"], 90),
        ("C2", ["S1", "S2"], 0),
        ("C3", ["S1"], 0),
    ]
    assert [(b["id"], b["storey_id"]) for b in view["beams"]] == [
        ("B1", "S1"),
        ("B2", "S1"),
        ("B3", "S1"),
        ("B4", "S1"),
        ("B5", "S1"),
        ("B6", "S2"),
    ]
    assert by_name["undo"]["history"]["redo_label"] == "Rotate C1 90°"
    assert by_name["props-multi-h"]["history"]["undo_label"] == "Edit 2 elements: h_mm"
    c1 = by_name["props-c1-angle"]["view"]["columns"][0]
    assert (c1["size_text"], c1["angle_deg"]) == ("300×400", 45)
    assert by_name["props-bad-b"]["detail"] == "C3: b_mm: 230.5 mm: use whole millimetres"
    assert by_name["props-undo"]["history"]["redo_label"] == "Edit B1: flange"
    assert by_name["delete-preview"]["preview"] == {
        "elements": ["B1"],
        "dependents": ["S1"],
        "loads": [],
        "warnings": [],
    }
    assert by_name["delete-b1"]["history"]["undo_label"] == "Delete B1 (+1 dependent)"
    restored = [e["id"] for e in by_name["delete-undo"]["project"]["elements"]]
    assert "B1" in restored and "S1" in restored
    assert by_name["slab-on-b1"]["view"]["slabs"][0]["boundary"] == ["B1", "W2", "B5", "B4", "W1"]
    assert by_name["walls-delete"]["history"]["undo_label"] == "Delete W1, W2 (+1 dependent)"
    cant = next(b for b in by_name["cant-c2"]["view"]["beams"] if b["id"] == "B7")
    assert (cant["is_cantilever"], cant["free_end"], cant["note_text"]) == (
        True,
        {"x_mm": 12000, "y_mm": 6000},
        "(cant.)",
    )
    assert by_name["cant-lone"]["detail"] == (
        "B8 is a cantilever with no back span or moment support"
    )
    assert by_name["cant-delete-preview"]["preview"]["warnings"] == [
        "B7 will become an unsupported cantilever"
    ]
    assert by_name["cant-undo"]["history"]["redo_label"] == "Add beam B7"
    (wall,) = by_name["wall-core"]["view"]["walls"]
    assert (wall["id"], wall["storey_ids"], wall["note_text"]) == ("W1", ["S1", "S2"], "(core)")
    (slab,) = by_name["slab-bc"]["view"]["slabs"]
    assert (slab["id"], slab["boundary"], slab["type_text"]) == (
        "S1",
        ["B2", "B3", "W1"],
        "two-way",
    )
    assert by_name["slab-type"]["view"]["slabs"][0]["type_text"] == "one-way"
    assert by_name["slab-type-bad"]["detail"] == (
        "S1: the panel is rectangular; choose one-way or two-way"
    )
    assert by_name["slab-wall-thickness"]["history"]["undo_label"] == (
        "Edit 2 elements: thickness_mm"
    )
    assert by_name["slab-wall-undo"]["view"]["walls"][0]["note_text"] == "(core)"
    assert by_name["cant-slab-bad"]["detail"] == (
        "S2 is a cantilever slab with no back slab across B1"
    )
    cant = by_name["cant-slab"]["view"]["slabs"][1]
    assert (cant["id"], cant["is_cantilever"], cant["boundary"]) == ("S2", True, ["B2"])
    edited = by_name["cant-slab-projection"]["view"]["slabs"][1]["polygon"]
    assert min(p["y_mm"] for p in edited) == -1315  # 115 + 1200 below B2
    assert by_name["cant-slab-delete-preview"]["preview"]["warnings"] == [
        "S2 will become an unsupported cantilever slab"
    ]
    assert by_name["cant-slab-beam-preview"]["preview"]["dependents"] == ["S1", "S2"]
    assert by_name["cant-slab-undo"]["history"]["redo_label"] == "Edit 2 elements: thickness_mm"


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE.write_text(
            json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == current, "Engine output changed: regenerate the fixture (see docstring)"
