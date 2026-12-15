"""Recorded pad design session for the UI tests (spec 22 step 1e).

One storey (Ground 3500 mm), one bay 2500 × 4500 mm, 300 × 300 columns at the corners on
pads, beams on every line, a two-way slab with superimposed dead 1.5 and imposed 2.5 kN/m²;
soil SP1 150 kPa, founding depth 1500 mm, gross. Validate, Design (J1), the Foundations table
and F1's design; the pad gap setting raised to 2000 mm as Settings sends it, validated (the
pads are warned); F1 given 800 × 800 × 300 as Properties sends it (L, B, h one commit
each), validated, Re-run (J2): F1 fails; F1's bars typed; SP1 switched to net on the Soils
page.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_foundation_design.py
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.session import ProjectSession

from .test_ui_fixture_design import Body
from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES

pytestmark = pytest.mark.timing  # child processes

FIXTURE = FIXTURES / "foundation-design-session.json"
WAIT_s = 60.0
CORNERS = ((0.0, 0.0), (2500.0, 0.0), (2500.0, 4500.0), (0.0, 4500.0))


def _column(x: float, y: float) -> dict[str, Any]:
    at = {"x_mm": x, "y_mm": y}
    return {"type": "add_column", "at": at, "storey_from": "S1", "b_mm": 300, "h_mm": 300}


def _beam(a: tuple[float, float], b: tuple[float, float]) -> dict[str, Any]:
    return {
        "type": "add_beam",
        "storey_id": "S1",
        "start": {"x_mm": a[0], "y_mm": a[1]},
        "end": {"x_mm": b[0], "y_mm": b[1]},
    }


def _area(load_type: str, value: float) -> dict[str, Any]:
    return {
        "type": "add_area_loads",
        "slab_ids": ["S1"],
        "load_type": load_type,
        "value_kN_per_m2": value,
    }


def _set(field: str, value: Any) -> dict[str, Any]:
    return {"type": "set_property", "ids": ["F1"], "field": field, "value": value}


def _size(length: float | None, width: float | None, thickness: float | None) -> Any:
    """As the Properties panel sends it: one dimension per commit, the others as stored."""
    return {"length_mm": length, "width_mm": width, "thickness_mm": thickness}


SOIL = {
    "type": "add_soil",
    "name": "Laterite",
    "bearing_capacity_kPa": 150,
    "unit_weight_kN_per_m3": 19,
    "founding_depth": 1500,
    "groundwater_depth": None,
    "allowable_basis": "gross",
}
PADS = {
    "type": "add_foundation",
    "foundation_type": "pad",
    "supports": ["C1", "C2", "C3", "C4"],
    "soil_ref": "SP1",
}

STEPS: list[tuple[str, str, str, Body, int]] = [
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    *((f"c{i}", "POST", "commands", _column(*p), 200) for i, p in enumerate(CORNERS, 1)),
    *(
        (f"b{i}", "POST", "commands", _beam(CORNERS[i], CORNERS[(i + 1) % 4]), 200)
        for i in range(4)
    ),
    (
        "slab",
        "POST",
        "commands",
        {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 1250, "y_mm": 2250}},
        200,
    ),
    (
        "types",
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "superimposed_dead", "imposed"]},
        200,
    ),
    ("sdl", "POST", "commands", _area("superimposed_dead", 1.5), 200),
    ("qk", "POST", "commands", _area("imposed", 2.5), 200),
    ("soil", "POST", "commands", SOIL, 200),
    ("pads", "POST", "commands", PADS, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("validate", "POST", "validate", None, 200),
    ("design", "POST", "jobs/design", None, 200),
    ("#join J1", "", "", None, 0),
    ("design-done", "GET", "jobs/J1", None, 200),
    ("view-after-design", "GET", "project/grids-storeys", None, 200),
    ("foundations", "GET", "results/foundations", None, 200),
    ("design-f1", "GET", "results/F1/foundation-design", None, 200),
    ("validate-after-design", "POST", "validate", None, 200),
    (
        "settings-gap",
        "POST",
        "project/settings",
        {"foundation_detailing": {"min_gap_mm": 2000}},
        200,
    ),
    ("view-after-gap", "GET", "project/grids-storeys", None, 200),
    ("validate-gap", "POST", "validate", None, 200),
    ("size-f1-l", "POST", "commands", _set("size", _size(800, None, None)), 200),
    ("size-f1-b", "POST", "commands", _set("size", _size(800, 800, None)), 200),
    ("size-f1", "POST", "commands", _set("size", _size(800, 800, 300)), 200),
    ("view-after-size", "GET", "project/grids-storeys", None, 200),
    ("validate-after-size", "POST", "validate", None, 200),
    ("rerun", "POST", "jobs/rerun-stale", None, 200),
    ("#join J2", "", "", None, 0),
    ("rerun-done", "GET", "jobs/J2", None, 200),
    ("view-after-rerun", "GET", "project/grids-storeys", None, 200),
    ("design-f1-rerun", "GET", "results/F1/foundation-design", None, 200),
    # the first fix offered, sent as the calc panel sends a suggestion's edit
    ("fix-f1", "POST", "commands", "#first suggestion of design-f1-rerun", 200),
    ("foundations-rerun", "GET", "results/foundations", None, 200),
    ("bars-f1", "POST", "commands", _set("bars", {"x": "Y16 @ 200", "y": None}), 200),
    (
        "soil-net",
        "POST",
        "commands",
        {"type": "edit_soil", "id": "SP1", "allowable_basis": "net"},
        200,
    ),
    ("view-after-soil", "GET", "project/grids-storeys", None, 200),
    # spec 22 step 2d: C2 at a +x boundary (inward -x, partner C1); the model check's actions
    (
        "boundary-c2",
        "POST",
        "commands",
        {"type": "set_property", "ids": ["C2"], "field": "boundary_side", "value": "+x"},
        200,
    ),
    ("validate-boundary", "POST", "validate", None, 200),
    ("combine-f3-f4", "POST", "commands", {"type": "combine_pads", "ids": ["F3", "F4"]}, 200),
    ("use-strap", "POST", "commands", {"type": "use_strap", "id": "F2"}, 200),
    ("validate-after-strap", "POST", "validate", None, 200),
    (
        "interior-f1",
        "POST",
        "commands",
        {
            "type": "set_property",
            "ids": ["F1"],
            "field": "interior_size",
            "value": {"length_mm": 2000, "width_mm": None, "thickness_mm": None},
        },
        200,
    ),
    ("view-after-strap", "GET", "project/grids-storeys", None, 200),
]


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    created = client.post(
        "/api/v1/project/create", json={"path": str(tmp_path / "job.mtsd")}, headers=headers
    )
    assert created.status_code == 200
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    recorded: list[dict[str, Any]] = []
    for name, method, route, body, status in STEPS:
        if name.startswith("#"):
            finished = session.analysis_jobs.join(name.split()[1], WAIT_s)
            assert finished is not None and finished.state != "running"
            continue
        sent = body
        if isinstance(sent, str):  # a suggestion's edit, as the calc panel sends it
            action = recorded[-1]["response"]["suggestions"][0]["action"]
            sent = {
                "type": "set_property",
                "ids": action["element_ids"],
                "field": action["field"],
                "value": action["value"],
            }
        if route == "project/settings":  # as the UI sends it: the current settings, changed
            assert isinstance(sent, dict)
            current = client.get("/api/v1/project/current", headers=headers).json()
            settings = current["project"]["settings"]
            changed = {**settings["foundation_detailing"], **sent["foundation_detailing"]}
            sent = {"settings": {**settings, "foundation_detailing": changed}}
        response = client.request(method, f"/api/v1/{route}", json=sent, headers=headers)
        assert response.status_code == status, (name, response.text)
        recorded.append(
            {
                "name": name,
                "method": method,
                "route": f"/api/v1/{route}",
                "body": sent,
                "status": status,
                "response": _fixed(response.json()),
            }
        )
    client.post("/api/v1/project/close", headers=headers)
    return recorded


def _rules(report: dict[str, Any]) -> list[str]:
    return [i["rule_id"] for i in report["issues"]]


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {s["name"]: s["response"] for s in _record(tmp_path)}
    assert by_name["design-done"]["message"].startswith("Designed ")
    rows = by_name["foundations"]["rows"]
    assert [r["element_id"] for r in rows] == ["F1", "F2", "F3", "F4"]
    assert all(r["status"] == "pass" for r in rows)
    pads = by_name["view-after-design"]["view"]["foundations"]
    assert all(p["note_text"] != "not sized" for p in pads)
    assert "FOOTING_TOO_CLOSE" not in _rules(by_name["validate-after-design"])
    assert "FOOTING_TOO_CLOSE" in _rules(by_name["validate-gap"])
    rerun = by_name["design-f1-rerun"]
    assert rerun["status"] == "fail" and not rerun["out_of_date"]
    assert rerun["size_text"] == "800 × 800 × 300"
    first = rerun["suggestions"][0]
    assert first["message"].startswith("Increase F1 plan from 800 × 800 to ")
    assert first["check_ids"] and set(first["check_ids"]) <= {
        s["id"] for s in rerun["design"]["steps"] if s["check"] and s["check"]["status"] == "fail"
    }
    assert [s["message"] for s in rerun["design"]["suggestions"]] == [
        s["message"] for s in rerun["suggestions"]
    ]
    soils = by_name["view-after-soil"]["view"]["soils"]
    assert soils[0]["allowable_basis"] == "net"
    actions = [i["action"] for i in by_name["validate-boundary"]["issues"] if i["action"]]
    assert {
        "label": "Use a strap footing",
        "command": {"type": "use_strap", "id": "F2"},
        "disabled_reason": None,
    } in actions
    assert any(a["command"]["type"] == "combine_pads" for a in actions)
    assert by_name["combine-f3-f4"]["history"]["undo_label"] == "Use a combined footing for F3 + F4"
    assert by_name["use-strap"]["history"]["undo_label"] == "Use a strap footing for C2 + C1"
    kinds = {
        e["id"]: (e["foundation_type"], e["supports"])
        for e in by_name["view-after-strap"]["project"]["elements"]
        if e["kind"] == "foundation"
    }
    assert kinds == {"F1": ("strap", ["C2", "C1"]), "F3": ("combined", ["C3", "C4"])}
    strap = next(e for e in by_name["view-after-strap"]["project"]["elements"] if e["id"] == "F1")
    assert strap["interior_size"]["length_mm"] == 2000


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == current
