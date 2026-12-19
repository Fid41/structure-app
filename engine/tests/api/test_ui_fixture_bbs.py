"""Recorded bar bending schedule session for the UI tests (spec 25 step 3b).

The designed one-bay frame of the pad design session (Ground, four columns on pads, beams,
a slab; Validate, Design J1), then the schedule: whole, Ground beams only, foundations only,
CSV, PDF with the BS 8666 header; wastage 5 % as Settings sends it; B1 deepened (the schedule
is out of date); a new beam B5 without a design (the whole schedule refused, the foundations
alone still given).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_bbs.py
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
from .test_ui_fixture_foundation_design import STEPS as DESIGN
from .test_ui_fixture_foundation_design import WAIT_s
from .test_ui_fixture_grids_storeys import _fixed
from .test_ui_fixtures import FIXTURES

pytestmark = pytest.mark.timing  # the design job's child process

FIXTURE = FIXTURES / "bbs-session.json"
BBS = "results/bbs"
HEADER = {
    "job_number": "",
    "project": "Hotel, site A",
    "made_by": "",
    "checked_by": "Q",
    "date": "2026-12-18",
    "revision": "P1",
    "company": "",
    "schedule_ref": "BBS-001",
    "drawing_ref": "S-201",
}
STEPS: list[tuple[str, str, str, Body, int]] = [
    *DESIGN[: [s[0] for s in DESIGN].index("view-after-design") + 1],
    ("bbs", "GET", BBS, None, 200),
    ("bbs-ground-beams", "GET", f"{BBS}?storey=S1&member_type=beam", None, 200),
    ("bbs-foundations", "GET", f"{BBS}?storey=", None, 200),
    ("bbs-csv", "GET", f"{BBS}.csv", None, 200),
    (
        "bbs-pdf",
        "POST",
        f"{BBS}.pdf",
        {"header": HEADER, "storey_ids": None, "member_types": None},
        200,
    ),
    ("settings-wastage", "POST", "project/settings", {"bbs_wastage_percent": 5}, 200),
    ("bbs-wastage", "GET", BBS, None, 200),
    (
        "deepen-b1",
        "POST",
        "commands",
        {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500},
        200,
    ),
    ("bbs-stale", "GET", BBS, None, 200),
    (
        "add-b5",
        "POST",
        "commands",
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"x_mm": 0, "y_mm": 2250},
            "end": {"x_mm": 2500, "y_mm": 2250},
        },
        200,
    ),
    ("bbs-refused", "GET", BBS, None, 422),
    ("bbs-refused-foundations", "GET", f"{BBS}?storey=", None, 200),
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
        if route == "project/settings":  # as the UI sends it: the current settings, changed
            assert isinstance(sent, dict)
            current = client.get("/api/v1/project/current", headers=headers).json()
            sent = {"settings": {**current["project"]["settings"], **sent}}
        response = client.request(method, f"/api/v1/{route}", json=sent, headers=headers)
        assert response.status_code == status, (name, response.text)
        kind = response.headers.get("content-type", "")
        answer: Any = (
            response.json()
            if kind.startswith("application/json")
            else f"{kind}: {len(response.content)} bytes"  # a file: its type and size only
        )
        recorded.append(
            {
                "name": name,
                "method": method,
                "route": f"/api/v1/{route}",
                "body": sent,
                "status": status,
                "response": _fixed(answer),
            }
        )
    client.post("/api/v1/project/close", headers=headers)
    return recorded


def test_recorded_session_follows_the_engine_rules(tmp_path: Path) -> None:
    by_name = {s["name"]: s["response"] for s in _record(tmp_path)}
    whole = by_name["bbs"]
    assert whole["rows"] and not whole["out_of_date"] and whole["partial"] == ""
    beams = by_name["bbs-ground-beams"]
    assert beams["partial"] == "Partial schedule: Ground – beams"
    assert {r["member_type"] for r in beams["rows"]} == {"beam"}
    marks = {r["cells"][1]: r["cells"][2] for r in whole["rows"]}
    assert all(marks[r["cells"][1]] == r["cells"][2] for r in beams["rows"])
    assert {r["member_type"] for r in by_name["bbs-foundations"]["rows"]} == {"foundation"}
    assert by_name["bbs-csv"].startswith("text/csv")
    assert by_name["bbs-pdf"].startswith("application/pdf")
    wasted = {t["label"]: t["value"] for t in by_name["bbs-wastage"]["totals"]}
    assert wasted["Wastage"].startswith("5 %")
    assert [r["cells"] for r in by_name["bbs-wastage"]["rows"]] == [
        r["cells"] for r in whole["rows"]
    ]
    assert by_name["bbs-stale"]["out_of_date"] is True
    assert "B5 has no stored design" in by_name["bbs-refused"]["detail"]
    assert by_name["bbs-refused-foundations"]["rows"]


def test_recorded_session_is_current(tmp_path: Path) -> None:
    steps = _record(tmp_path)
    if os.environ.get("UPDATE_UI_FIXTURES"):
        FIXTURE.write_text(json.dumps({"steps": steps}, indent=2) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == {"steps": steps}
