"""Recorded member drawing session for the UI tests (spec 26 step 2, unit 6.4a-2).

The designed one-bay frame of the pad design session (Ground, four columns on pads, beams,
a slab; Validate, Design J1), then the drawings: the list, a beam elevation and sections, the
slab plan, a pad; B1 deepened (every drawing of B1 out of date); then a column C5 and a beam
B5 continuing B1's line without a design: the list still lists every drawing, B1's line
refuses with the engine's reason and the others open with provisional marks (founder).

Regenerate after an intended engine change:
    UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixture_drawings.py
"""

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from . import test_ui_fixture_bbs as bbs
from .test_ui_fixture_design import Body
from .test_ui_fixture_foundation_design import STEPS as DESIGN
from .test_ui_fixture_foundation_design import _beam, _column
from .test_ui_fixtures import FIXTURES

pytestmark = pytest.mark.timing  # the design job's child process

FIXTURE = FIXTURES / "drawings-session.json"
LIST = "results/drawings"


def one(drawing_id: str) -> str:
    return f"{LIST}/{quote(drawing_id, safe='')}"


STEPS: list[tuple[str, str, str, Body, int]] = [
    *DESIGN[: [s[0] for s in DESIGN].index("view-after-design") + 1],
    ("drawings", "GET", LIST, None, 200),
    ("drawing-beam", "GET", one("beam:B1"), None, 200),
    ("drawing-slab", "GET", one("slab:S1"), None, 200),
    ("drawing-pad", "GET", one("foundation:F1"), None, 200),
    (
        "deepen-b1",
        "POST",
        "commands",
        {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500},
        200,
    ),
    ("drawings-stale", "GET", LIST, None, 200),
    ("beam-stale", "GET", one("beam:B1"), None, 200),
    ("add-c5", "POST", "commands", _column(5000.0, 0.0), 200),
    ("add-b5", "POST", "commands", _beam((2500.0, 0.0), (5000.0, 0.0)), 200),
    ("drawings-partial", "GET", LIST, None, 200),
    ("drawing-refused", "GET", one("beam:B1+B5"), None, 422),
    ("drawing-provisional", "GET", one("beam:B3"), None, 200),
]


def _record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setattr(bbs, "STEPS", STEPS)
    return bbs._record(tmp_path)


def test_recorded_session_follows_the_engine_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_name = {s["name"]: s["response"] for s in _record(tmp_path, monkeypatch)}
    heads = {d["id"]: d for d in by_name["drawings"]["drawings"]}
    assert {"beam:B1", "slab:S1", "foundation:F1"} <= heads.keys()
    assert not any(d["out_of_date"] for d in heads.values())
    beam = by_name["drawing-beam"]
    assert beam["views"] and all(len(v["bounds"]) == 4 for v in beam["views"])
    labels = [i for v in beam["views"] for i in v["items"] if ":label:" in f":{i['id']}"]
    assert labels and all(i["type"] == "text" and i["width_mm"] > 0 for i in labels)
    stale = {d["id"]: d for d in by_name["drawings-stale"]["drawings"]}
    assert stale["beam:B1"]["out_of_date"] is True
    assert by_name["beam-stale"]["out_of_date"] is True
    partial = {d["id"]: d for d in by_name["drawings-partial"]["drawings"]}
    reason = "B5 has no stored design: run Design first"
    assert partial["beam:B1+B5"]["reason"] == reason
    assert by_name["drawing-refused"]["detail"] == reason
    assert all(d["provisional_marks"] for d in partial.values())
    assert by_name["drawing-provisional"]["provisional_marks"] is True


def test_recorded_session_is_current(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = _record(tmp_path, monkeypatch)
    if os.environ.get("UPDATE_UI_FIXTURES"):
        FIXTURE.write_text(json.dumps({"steps": steps}, indent=2) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == {"steps": steps}
