"""Recorded design session for the UI tests (spec 18 step 2b-1).

One storey: columns C1, C2, C3 at x = 0, 6000, 10000; B1 (230 × 250, too shallow: fails) and
B2 (300 × 600); superimposed dead and imposed line loads. Validate, Design (job J1), the view
and both beams' designs; apply B1's "h" suggestion (the edit the engine stored); B1's design
out of date; validate, Re-run (J2, designs again), the view and B1's design (passes).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_design.py
"""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.session import ProjectSession

from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES

pytestmark = pytest.mark.timing  # child processes

FIXTURE = FIXTURES / "design-session.json"
WAIT_s = 60.0
Body = Any | Callable[[dict[str, Any]], Any]


def _column(x_mm: float) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x_mm, "y_mm": 0}, "storey_from": "S1"}


def _beam(x1: float, x2: float, b: float, h: float) -> dict[str, Any]:
    return {
        "type": "add_beam",
        "storey_id": "S1",
        "start": {"x_mm": x1, "y_mm": 0},
        "end": {"x_mm": x2, "y_mm": 0},
        "b_mm": b,
        "h_mm": h,
    }


def _line(beam: str, load_type: str, value: float) -> dict[str, Any]:
    return {
        "type": "add_line_loads",
        "target_ids": [beam],
        "load_type": load_type,
        "value_kN_per_m": value,
    }


def _apply_h(by_name: dict[str, Any]) -> Any:
    """The set_property the engine stored with B1's h suggestion (what the button sends)."""
    found = next(s for s in by_name["design-b1"]["suggestions"] if s["field"] == "h_mm")
    action = found["action"]
    return {
        "type": "set_property",
        "ids": action["element_ids"],
        "field": "h_mm",
        "value": action["value"],
    }


_BARS_B2 = {
    "type": "set_property",
    "ids": ["B2"],
    "field": "bars",
    "value": {
        "bottom": "3Y25/2Y16",  # typed as the engineer types it (spec 18 step 4b)
        "top_start": None,
        "top_end": None,
    },
}
_BAD_BARS_B2 = {**_BARS_B2, "value": {"bottom": "3Y14", "top_start": None, "top_end": None}}
_LEGS_B2 = {"type": "set_property", "ids": ["B2"], "field": "link_legs", "value": 3}
_AUTO_B2 = {
    "type": "set_property",
    "ids": ["B2"],
    "field": "bars",
    "value": {"bottom": None, "top_start": None, "top_end": None},
}

STEPS: list[tuple[str, str, str, Body, int]] = [
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("c1", "POST", "commands", _column(0), 200),
    ("c2", "POST", "commands", _column(6000), 200),
    ("c3", "POST", "commands", _column(10000), 200),
    ("b1", "POST", "commands", _beam(0, 6000, 230, 250), 200),
    ("b2", "POST", "commands", _beam(6000, 10000, 300, 600), 200),
    (
        "types",
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "superimposed_dead", "imposed"]},
        200,
    ),
    ("sdl-b1", "POST", "commands", _line("B1", "superimposed_dead", 15), 200),
    ("qk-b1", "POST", "commands", _line("B1", "imposed", 8), 200),
    ("sdl-b2", "POST", "commands", _line("B2", "superimposed_dead", 10), 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("validate", "POST", "validate", None, 200),
    ("design", "POST", "jobs/design", None, 200),
    ("#join J1", "", "", None, 0),
    ("design-done", "GET", "jobs/J1", None, 200),
    ("view-after-design", "GET", "project/grids-storeys", None, 200),
    ("beams", "GET", "results/beams", None, 200),
    ("design-b1", "GET", "results/B1/design", None, 200),
    ("design-b2", "GET", "results/B2/design", None, 200),
    ("apply-h", "POST", "commands", _apply_h, 200),
    ("design-b1-stale", "GET", "results/B1/design", None, 200),
    ("validate-after-edit", "POST", "validate", None, 200),
    ("rerun", "POST", "jobs/rerun-stale", None, 200),
    ("#join J2", "", "", None, 0),
    ("rerun-done", "GET", "jobs/J2", None, 200),
    ("view-after-rerun", "GET", "project/grids-storeys", None, 200),
    ("design-b1-rerun", "GET", "results/B1/design", None, 200),
    ("beams-after-rerun", "GET", "results/beams", None, 200),
    # 2b-2: an engineer's bar choice and a beam detailing setting mark beams out of date
    ("bars-b2-bad", "POST", "commands", _BAD_BARS_B2, 422),
    ("bars-b2", "POST", "commands", _BARS_B2, 200),
    ("beams-stale", "GET", "results/beams", None, 200),
    ("legs-b2", "POST", "commands", _LEGS_B2, 200),
    ("bars-b2-auto", "POST", "commands", _AUTO_B2, 200),
    (
        "settings-detailing",
        "POST",
        "project/settings",
        {"beam_detailing": {"link_diameter_mm": 8}},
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
            changed = {**settings["beam_detailing"], **sent["beam_detailing"]}
            sent = {"settings": {**settings, "beam_detailing": changed}}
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
    statuses = {
        r["element_id"]: r["status"] for r in by_name["view-after-design"]["project"]["results"]
    }
    # B2 fails too: B1 (the smaller section) designs support B between them
    assert (statuses["B1"], statuses["B2"]) == ("fail", "fail")
    b1 = by_name["design-b1"]
    assert b1["design"]["status"] == "fail" and not b1["out_of_date"]
    assert any(s["action"] for s in b1["suggestions"])
    assert len(b1["suggestions"]) == len(b1["design"]["suggestions"])
    assert by_name["design-b1-stale"]["out_of_date"]
    assert by_name["rerun-done"]["message"].startswith("Designed ")
    assert by_name["design-b1-rerun"]["design"]["status"] == "pass"
    rows = by_name["beams"]["rows"]
    assert [r["element_id"] for r in rows] == ["B1", "B2"] and rows[0]["status"] == "fail"
    stale = {r["element_id"]: r["out_of_date"] for r in by_name["beams-stale"]["rows"]}
    assert stale == {"B1": True, "B2": True}  # a choice on B2 marks its whole line
    assert "bar size 14" in by_name["bars-b2-bad"]["detail"]
    beams = by_name["bars-b2"]["view"]["beams"]
    typed = next(b for b in beams if b["id"] == "B2")["bars_text"]
    assert typed == {"bottom": "3Y25 / 2Y16 (2 layers)", "top_start": None, "top_end": None}
    detailing = by_name["settings-detailing"]["project"]["settings"]["beam_detailing"]
    assert detailing["link_diameter_mm"] == 8
    after = {
        r["element_id"]: r["status"] for r in by_name["view-after-settings"]["project"]["results"]
    }
    assert set(after.values()) == {"out_of_date"}  # a design-basis change marks everything


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == current
