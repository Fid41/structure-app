"""Recorded slab design session for the UI tests (spec 19 step 3b-2).

One storey, two bays of 6000 × 4500 mm with columns at every corner and beams on every line;
two-way slabs S1 (left) and S2 (right); superimposed dead 1.5 and imposed 2.5 kN/m². Validate,
Design (J1), the view, the Slabs table and S1's design (corner panel); S1's edge over the
shared beam set discontinuous (the edit the Properties panel sends) → S1 out of date; validate,
Re-run (J2), S1's design again (other panel case); the largest slab bar set to Y20.

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_slab_design.py
"""

import itertools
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

FIXTURE = FIXTURES / "slab-design-session.json"
WAIT_s = 60.0
XS, YS = (0.0, 6000.0, 12000.0), (0.0, 4500.0)


def _column(x: float, y: float) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"}


def _beam(a: tuple[float, float], b: tuple[float, float]) -> dict[str, Any]:
    return {
        "type": "add_beam",
        "storey_id": "S1",
        "start": {"x_mm": a[0], "y_mm": a[1]},
        "end": {"x_mm": b[0], "y_mm": b[1]},
    }


def _slab(x: float) -> dict[str, Any]:
    return {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": x, "y_mm": 2250}}


def _area(load_type: str, value: float) -> dict[str, Any]:
    return {
        "type": "add_area_loads",
        "slab_ids": ["S1", "S2"],
        "load_type": load_type,
        "value_kN_per_m2": value,
    }


def _shared_edge_discontinuous(by_name: dict[str, Any]) -> Any:
    """What the Properties panel sends: S1's continuous edge (the shared beam) overridden."""
    s1 = next(s for s in by_name["view-after-design"]["view"]["slabs"] if s["id"] == "S1")
    shared = next(e for e in s1["edges"] if e["detected"] == "continuous")
    value = [{"member_id": m, "condition": "discontinuous"} for m in shared["members"]]
    return {"type": "set_property", "ids": ["S1"], "field": "edge_overrides", "value": value}


STEPS: list[tuple[str, str, str, Body, int]] = [
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    *((f"c{x:g}-{y:g}", "POST", "commands", _column(x, y), 200) for x in XS for y in YS),
    *(
        (f"bx{x0:g}-{y:g}", "POST", "commands", _beam((x0, y), (x1, y)), 200)
        for y in YS
        for x0, x1 in itertools.pairwise(XS)
    ),
    *((f"by{x:g}", "POST", "commands", _beam((x, 0), (x, 4500)), 200) for x in XS),
    ("s1", "POST", "commands", _slab(3000), 200),
    ("s2", "POST", "commands", _slab(9000), 200),
    (
        "types",
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "superimposed_dead", "imposed"]},
        200,
    ),
    ("sdl", "POST", "commands", _area("superimposed_dead", 1.5), 200),
    ("qk", "POST", "commands", _area("imposed", 2.5), 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("validate", "POST", "validate", None, 200),
    ("design", "POST", "jobs/design", None, 200),
    ("#join J1", "", "", None, 0),
    ("design-done", "GET", "jobs/J1", None, 200),
    ("view-after-design", "GET", "project/grids-storeys", None, 200),
    ("slabs", "GET", "results/slabs", None, 200),
    ("design-s1", "GET", "results/S1/slab-design", None, 200),
    ("edge-s1", "POST", "commands", _shared_edge_discontinuous, 200),
    ("design-s1-stale", "GET", "results/S1/slab-design", None, 200),
    ("slabs-stale", "GET", "results/slabs", None, 200),
    ("validate-after-edit", "POST", "validate", None, 200),
    ("rerun", "POST", "jobs/rerun-stale", None, 200),
    ("#join J2", "", "", None, 0),
    ("rerun-done", "GET", "jobs/J2", None, 200),
    ("view-after-rerun", "GET", "project/grids-storeys", None, 200),
    ("design-s1-rerun", "GET", "results/S1/slab-design", None, 200),
    ("settings-slab-bars", "POST", "project/settings", {"slab_detailing": {"max_bar_mm": 20}}, 200),
    ("view-after-settings", "GET", "project/grids-storeys", None, 200),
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
    by_name: dict[str, Any] = {}
    for name, method, route, body, status in STEPS:
        if name.startswith("#"):
            finished = session.analysis_jobs.join(name.split()[1], WAIT_s)
            assert finished is not None and finished.state != "running"
            continue
        sent = body(by_name) if callable(body) else body
        if route == "project/settings":  # as the UI sends it: the current settings, changed
            current = client.get("/api/v1/project/current", headers=headers).json()
            settings = current["project"]["settings"]
            changed = {**settings["slab_detailing"], **sent["slab_detailing"]}
            sent = {"settings": {**settings, "slab_detailing": changed}}
        response = client.request(method, f"/api/v1/{route}", json=sent, headers=headers)
        assert response.status_code == status, (name, response.text)
        by_name[name] = response.json()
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


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {s["name"]: s["response"] for s in _record(tmp_path)}
    assert by_name["design-done"]["message"].startswith("Designed ")
    rows = {r["element_id"]: r for r in by_name["slabs"]["rows"]}
    assert set(rows) == {"S1", "S2"}
    s1 = by_name["design-s1"]
    assert s1["method"] == "two-way panel" and not s1["out_of_date"]
    assert s1["edges_text"].startswith("Case ") and rows["S1"]["edges_text"] == s1["edges_text"]
    assert rows["S1"]["bottom_x"] and rows["S1"]["bottom_y"]
    assert by_name["design-s1-stale"]["out_of_date"]
    stale = {r["element_id"]: r["out_of_date"] for r in by_name["slabs-stale"]["rows"]}
    assert stale["S1"]
    assert by_name["rerun-done"]["message"].startswith("Designed ")
    rerun = by_name["design-s1-rerun"]
    assert not rerun["out_of_date"] and rerun["edges_text"] != s1["edges_text"]
    detailing = by_name["settings-slab-bars"]["project"]["settings"]["slab_detailing"]
    assert detailing["max_bar_mm"] == 20


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == current
