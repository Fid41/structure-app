"""Recorded analysis session for the UI tests (spec 17 step 2c).

One storey, grid A-B / 1-2: columns C1 on A/1 and C2 on B/1, beam B1 between them (the model
check gives two warnings: no foundations). Validate, analyse (job J1, done), the view after
it and the traces of C1 and B1; edit C1 (out of date, its trace too), validate, re-run
out-of-date (J2), the view after it; a job held part-way (J3, progress "Analysing L3 (2/4)")
then cancelled; a job whose child fails (J4).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_analysis.py
"""

import itertools
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.session import ProjectSession
from engine.jobs.runner import AnalysisJobs
from jobs.analysis_children import failing_child, progress_child

from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES

pytestmark = pytest.mark.timing  # child processes

FIXTURE = FIXTURES / "analysis-session.json"
WAIT_s = 60.0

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


def _column(x_mm: float) -> dict[str, Any]:
    return {"type": "add_column", "at": {"x_mm": x_mm, "y_mm": 0}, "storey_from": "S1"}


_B1 = {
    "type": "add_beam",
    "storey_id": "S1",
    "start": {"x_mm": 0, "y_mm": 0},
    "end": {"x_mm": 6000, "y_mm": 0},
}
_EDIT = {"type": "set_property", "ids": ["C1"], "field": "b_mm", "value": 300}
_CHILDREN = {"progress": (progress_child, 3), "failing": (failing_child, 4)}

# (name, method, route under /api/v1, body, expected status). "#join Jn" waits for job n to
# end, "#started Jn" waits for its first progress, "#child x" swaps the runner's child (job
# ids go on from the next number so they stay unique in the recording).
STEPS: list[tuple[str, str, str, Any, int]] = [
    ("add-grid", "POST", "project/grids", _GRID, 200),
    ("add-ground", "POST", "project/storeys", {"name": "Ground", "height": 3500}, 200),
    ("c1", "POST", "commands", _column(0), 200),
    ("c2", "POST", "commands", _column(6000), 200),
    ("b1", "POST", "commands", _B1, 200),
    ("load", "GET", "project/grids-storeys", None, 200),
    ("trace-before-run", "GET", "results/C1/trace", None, 404),
    ("column-loads-before-run", "GET", "results/column-loads", None, 200),
    ("validate", "POST", "validate", None, 200),
    ("analyse", "POST", "jobs/analyse", None, 200),
    ("#join J1", "", "", None, 0),
    ("job-done", "GET", "jobs/J1", None, 200),
    ("view-after-run", "GET", "project/grids-storeys", None, 200),
    ("trace-c1", "GET", "results/C1/trace", None, 200),
    ("trace-b1", "GET", "results/B1/trace", None, 200),
    ("column-loads", "GET", "results/column-loads", None, 200),
    ("edit", "POST", "commands", _EDIT, 200),
    ("trace-c1-stale", "GET", "results/C1/trace", None, 200),
    ("column-loads-stale", "GET", "results/column-loads", None, 200),
    ("validate-after-edit", "POST", "validate", None, 200),
    ("rerun", "POST", "jobs/rerun-stale", None, 200),
    ("#join J2", "", "", None, 0),
    ("rerun-done", "GET", "jobs/J2", None, 200),
    ("view-after-rerun", "GET", "project/grids-storeys", None, 200),
    ("trace-c1-rerun", "GET", "results/C1/trace", None, 200),
    ("#child progress", "", "", None, 0),
    ("analyse-held", "POST", "jobs/analyse", None, 200),
    ("#started J3", "", "", None, 0),
    ("job-progress", "GET", "jobs/J3", None, 200),
    ("cancel", "POST", "jobs/J3/cancel", None, 200),
    ("#child failing", "", "", None, 0),
    ("analyse-failing", "POST", "jobs/analyse", None, 200),
    ("#join J4", "", "", None, 0),
    ("job-failed", "GET", "jobs/J4", None, 200),
    # a design-basis change marks the analysed results; the plan reads the view again
    (
        "settings-unit-weight",
        "POST",
        "project/settings",
        {"concrete_unit_weight_kN_per_m3": 24.5},
        200,
    ),
    ("view-after-settings", "GET", "project/grids-storeys", None, 200),
]


def _control(session: ProjectSession, name: str) -> None:
    action, arg = name.split()
    jobs = session.analysis_jobs
    if action == "#join":
        finished = jobs.join(arg, WAIT_s)
        assert finished is not None and finished.state != "running"
    elif action == "#started":
        end = time.monotonic() + WAIT_s
        while (status := jobs.status(arg)) is not None and status.message == "Starting":
            assert time.monotonic() < end
            time.sleep(0.02)
    else:
        child, next_id = _CHILDREN[arg]
        session.analysis_jobs = AnalysisJobs(session._store_job, child)
        session.analysis_jobs._ids = itertools.count(next_id)


def _record(tmp_path: Path) -> list[dict[str, Any]]:
    client = TestClient(create_app("fixture-token"))
    headers = {TOKEN_HEADER: "fixture-token"}
    path = tmp_path / "job.mtsd"
    created = client.post("/api/v1/project/create", json={"path": str(path)}, headers=headers)
    assert created.status_code == 200
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    recorded = []
    for name, method, route, body, status in STEPS:
        if name.startswith("#"):
            _control(session, name)
            continue
        if route == "project/settings":  # as the UI sends it: the current settings, changed
            current = client.get("/api/v1/project/current", headers=headers).json()
            body = {"settings": {**current["project"]["settings"], **body}}
        response = client.request(method, f"/api/v1/{route}", json=body, headers=headers)
        assert response.status_code == status, (name, response.text)
        recorded.append(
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
    return recorded


def _statuses(response: Any) -> dict[str, str]:
    return {r["element_id"]: r["status"] for r in response["project"]["results"]}


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {step["name"]: step["response"] for step in _record(tmp_path)}
    assert by_name["validate"]["summary_text"] == "0 errors, 2 warnings"
    assert by_name["analyse"]["state"] == "running"
    done = by_name["job-done"]
    assert (done["state"], done["written"], done["message"]) == (
        "done",
        3,
        "Analysed 3 elements · 2 warnings",
    )
    after = _statuses(by_name["view-after-run"])
    assert after == {"C1": "not_designed", "C2": "not_designed", "B1": "not_designed"}
    stale = {k for k, v in _statuses(by_name["edit"]).items() if v == "out_of_date"}
    assert stale == {"C1", "C2", "B1"}  # C1's size reaches B1 (support width), C2 under B1
    assert by_name["rerun-done"]["message"] == "Analysed 3 elements · 2 warnings"
    assert set(_statuses(by_name["view-after-rerun"]).values()) == {"not_designed"}
    progress = by_name["job-progress"]
    assert (progress["id"], progress["state"], progress["message"]) == (
        "J3",
        "running",
        "Analysing L3 (2/4)",
    )
    # traces: none before a run; the column's takedown by storey; out of date after the edit
    assert by_name["trace-before-run"] == {"detail": "C1 has no stored calc trace"}
    trace = by_name["trace-c1"]
    assert not trace["out_of_date"] and trace["input_hash"] == trace["current_hash"]
    assert {st["group"] for st in trace["steps"]} == {"takedown"}
    assert all(st["id"].startswith("column.C1.takedown.S1.") for st in trace["steps"])
    assert {st["group"] for st in by_name["trace-b1"]["steps"]} >= {"loads", "analysis"}
    assert by_name["trace-c1-stale"]["out_of_date"]
    assert not by_name["trace-c1-rerun"]["out_of_date"]
    # column loads: one row per column base, out of date after the edit
    assert by_name["column-loads-before-run"]["rows"] == []
    rows = by_name["column-loads"]["rows"]
    assert [(r["element_id"], r["out_of_date"]) for r in rows] == [("C1", False), ("C2", False)]
    assert rows[0]["gk"]["text"] == trace["steps"][-3]["value_text"]  # base Gk, as the trace
    stale = by_name["column-loads-stale"]["rows"]
    assert [r["out_of_date"] for r in stale] == [True, True]
    assert by_name["cancel"]["state"] == "cancelled"
    assert by_name["settings-unit-weight"]["marked_out_of_date"] == 3
    view = by_name["view-after-settings"]["view"]
    assert {c["status"] for c in view["columns"]} == {"out_of_date"}
    assert {b["status"] for b in view["beams"]} == {"out_of_date"}
    failed = by_name["job-failed"]
    assert (failed["state"], failed["error"]) == (
        "failed",
        "B1: end at N2 is not supported by a column, wall or beam",
    )


def test_ui_fixture_matches_the_engine(tmp_path: Path) -> None:
    current = {"steps": _record(tmp_path)}
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        text = json.dumps(current, indent=2, ensure_ascii=False) + "\n"
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == current
