"""Recorded column design session for the UI tests (spec 20 step 2d).

Two storeys (Ground 3500, First 3000 mm), two bays of 6000 × 4500 mm, 230 × 230 columns at
every corner through both storeys, beams on every line and two-way slabs on both storeys;
superimposed dead 1.5 and imposed 2.5 kN/m²; C1 given 4Y16 at First (the design picks 4Y25
there), so it fails. Validate, Design (J1), the Columns table and
C1's design (fixes worked out in the request); C1's Ground bars
typed, then applied to all storeys, and a link size, as the Properties panel sends them (C1
alone out of date); validate, Re-run (J2), C1 again; C1's first fix applied as the calc panel
sends it; the column link size setting (only columns out of date).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_column_design.py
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

FIXTURE = FIXTURES / "column-design-session.json"
WAIT_s = 60.0
XS, YS = (0.0, 6000.0, 12000.0), (0.0, 4500.0)
STOREYS = ("S1", "S2")


def _column(x: float, y: float) -> dict[str, Any]:
    at = {"x_mm": x, "y_mm": y}
    return {"type": "add_column", "at": at, "storey_from": "S1", "storey_to": "S2"}


def _beam(storey: str, a: tuple[float, float], b: tuple[float, float]) -> dict[str, Any]:
    return {
        "type": "add_beam",
        "storey_id": storey,
        "start": {"x_mm": a[0], "y_mm": a[1]},
        "end": {"x_mm": b[0], "y_mm": b[1]},
    }


def _beams(storey: str) -> list[tuple[str, str, str, Body, int]]:
    along = [
        (f"bx{storey}-{x0:g}-{y:g}", "POST", "commands", _beam(storey, (x0, y), (x1, y)), 200)
        for y in YS
        for x0, x1 in itertools.pairwise(XS)
    ]
    across = [
        (f"by{storey}-{x:g}", "POST", "commands", _beam(storey, (x, 0), (x, 4500)), 200) for x in XS
    ]
    return [*along, *across]


def _slab(storey: str, x: float) -> dict[str, Any]:
    return {"type": "add_slab", "storey_id": storey, "at": {"x_mm": x, "y_mm": 2250}}


def _area(load_type: str, value: float) -> dict[str, Any]:
    return {
        "type": "add_area_loads",
        "slab_ids": ["S1", "S2", "S3", "S4"],
        "load_type": load_type,
        "value_kN_per_m2": value,
    }


def _first_fix(by_name: dict[str, Any]) -> Any:
    """What the calc panel sends for C1's first suggestion ("Use 4Y25 at First")."""
    action = by_name["design-c1-rerun"]["suggestions"][0]["action"]
    ids, field, value = action["element_ids"], action["field"], action["value"]
    return {"type": "set_property", "ids": ids, "field": field, "value": value}


def _bars(value: dict[str, Any]) -> dict[str, Any]:
    return {"type": "set_property", "ids": ["C1"], "field": "bars", "value": value}


STEPS: list[tuple[str, str, str, Body, int]] = [
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("add-first", "POST", "project/storeys", {"name": "First", "height": 3000}, 200),
    *((f"c{x:g}-{y:g}", "POST", "commands", _column(x, y), 200) for x in XS for y in YS),
    *_beams("S1"),
    *_beams("S2"),
    *(
        (f"slab{s}-{x:g}", "POST", "commands", _slab(s, x), 200)
        for s in STOREYS
        for x in (3000, 9000)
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
    ("bars-c1-first", "POST", "commands", _bars({"S2": "4Y16"}), 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("validate", "POST", "validate", None, 200),
    ("design", "POST", "jobs/design", None, 200),
    ("#join J1", "", "", None, 0),
    ("design-done", "GET", "jobs/J1", None, 200),
    ("view-after-design", "GET", "project/grids-storeys", None, 200),
    ("columns", "GET", "results/columns", None, 200),
    ("design-c1", "GET", "results/C1/column-design", None, 200),
    ("bars-c1-ground", "POST", "commands", _bars({"S1": "8Y12"}), 200),
    ("bars-c1-bad", "POST", "commands", _bars({"S1": "8Y14"}), 422),
    ("bars-c1-all", "POST", "commands", _bars({"S1": "8Y12", "S2": "8Y12"}), 200),
    (
        "link-c1-ground",
        "POST",
        "commands",
        {"type": "set_property", "ids": ["C1"], "field": "link_mm", "value": {"S1": 10}},
        200,
    ),
    ("view-after-bars", "GET", "project/grids-storeys", None, 200),
    ("design-c1-stale", "GET", "results/C1/column-design", None, 200),
    ("columns-stale", "GET", "results/columns", None, 200),
    ("validate-after-edit", "POST", "validate", None, 200),
    ("rerun", "POST", "jobs/rerun-stale", None, 200),
    ("#join J2", "", "", None, 0),
    ("rerun-done", "GET", "jobs/J2", None, 200),
    ("view-after-rerun", "GET", "project/grids-storeys", None, 200),
    ("design-c1-rerun", "GET", "results/C1/column-design", None, 200),
    ("apply-fix", "POST", "commands", _first_fix, 200),
    ("view-after-fix", "GET", "project/grids-storeys", None, 200),
    (
        "settings-column-link",
        "POST",
        "project/settings",
        {"column_detailing": {"link_mm": 10}},
        200,
    ),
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
            changed = {**settings["column_detailing"], **sent["column_detailing"]}
            sent = {"settings": {**settings, "column_detailing": changed}}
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


def _statuses(view: dict[str, Any], kind: str) -> dict[str, str]:
    return {e["id"]: e["status"] for e in view["view"][kind]}


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {s["name"]: s["response"] for s in _record(tmp_path)}
    assert by_name["design-done"]["message"].startswith("Designed ")
    rows = by_name["columns"]["rows"]
    assert len(rows) == 12  # 6 columns × 2 storeys
    c1 = by_name["design-c1"]
    assert [s["storey_name"] for s in c1["storeys"]] == ["Ground", "First"]
    assert c1["fixes_state"] == "ready" and c1["suggestions"]
    stale = by_name["design-c1-stale"]
    assert stale["out_of_date"] and stale["fixes_state"] == "out_of_date"
    after_bars = _statuses(by_name["view-after-bars"], "columns")
    assert [c for c, s in after_bars.items() if s == "out_of_date"] == ["C1"]
    assert by_name["rerun-done"]["message"].startswith("Designed ")
    rerun = by_name["design-c1-rerun"]
    assert not rerun["out_of_date"] and rerun["storeys"][0]["bars"] == "8Y12"
    after = by_name["view-after-settings"]["view"]
    stale_kinds = {
        kind
        for kind in ("columns", "beams", "slabs")
        for e in after[kind]
        if e["status"] == "out_of_date"
    }
    assert stale_kinds == {"columns"}


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == current
