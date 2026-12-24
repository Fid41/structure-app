"""Recorded member drawing session for the UI tests (spec 26 step 2, unit 6.4a-2).

The designed one-bay frame of the pad design session (Ground, four columns on pads, beams,
a slab; Validate, Design J1), then the drawings: the list, a beam elevation and sections, the
slab plan, a pad; B1 deepened (every drawing of B1 out of date); then a column C5 and a beam
B5 continuing B1's line without a design: the list still lists every drawing, B1's line
refuses with the engine's reason and the others open with provisional marks (founder).
Unit 6.4b-2, before B1 is deepened: B1's bottom-bar label dragged onto a dimension figure
(clash), the span dimension dragged, the label reset, a note added, edited and deleted, the
drawing number and the project's company set; each edit followed by the list and the beam, as
the viewer reads them again.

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


def bars(drawing_id: str, item: str) -> str:
    return f"{one(drawing_id)}/bars?item={quote(item, safe='')}"


STEPS: list[tuple[str, str, str, Body, int]] = [
    *DESIGN[: [s[0] for s in DESIGN].index("view-after-design") + 1],
    ("drawings", "GET", LIST, None, 200),
    ("drawing-beam", "GET", one("beam:B1"), None, 200),
    ("drawing-slab", "GET", one("slab:S1"), None, 200),
    ("drawing-pad", "GET", one("foundation:F1"), None, 200),
    *(
        step
        for name, body in [
            (
                "move-label",
                {
                    "type": "move_drawing_label",
                    "drawing_id": "beam:B1",
                    "item_id": "label:span1:bottom:1",
                    "dx_mm": 0.0,
                    "dy_mm": -3.0,
                },
            ),
            (
                "move-dimension",
                {
                    "type": "move_drawing_dimension",
                    "drawing_id": "beam:B1",
                    "item_id": "dim:span1",
                    "offset_mm": -2.0,
                    "along_mm": 6.0,
                },
            ),
            (
                "reset-label",
                {
                    "type": "reset_drawing_item",
                    "drawing_id": "beam:B1",
                    "item_id": "label:span1:bottom:1",
                },
            ),
            (
                "add-note",
                {"type": "add_drawing_note", "drawing_id": "beam:B1", "text": "Laps as BS 8666"},
            ),
            (
                "edit-note",
                {
                    "type": "edit_drawing_note",
                    "drawing_id": "beam:B1",
                    "note_id": "N1",
                    "text": "Laps to BS 8666",
                },
            ),
            (
                "delete-note",
                {"type": "delete_drawing_note", "drawing_id": "beam:B1", "note_id": "N1"},
            ),
            (
                "set-number",
                {"type": "set_drawing_title", "drawing_id": "beam:B1", "number": "S-101"},
            ),
            (
                "set-company",
                {
                    "type": "set_title_block",
                    "company": "Metta Tech",
                    "drawn_by": "",
                    "checked_by": "",
                },
            ),
        ]
        for step in [
            (name, "POST", "commands", body, 200),
            (f"{name}-list", "GET", LIST, None, 200),
            (f"{name}-beam", "GET", one("beam:B1"), None, 200),
        ]
    ),
    ("bars-target", "GET", bars("beam:B1", "label:span1:bottom:1"), None, 200),
    ("bars-slab", "GET", bars("slab:S1", "label:S1:x_span:bottom:1"), None, 200),
    (
        "set-bars",
        "POST",
        "commands",
        {
            "type": "set_drawing_bars",
            "drawing_id": "beam:B1",
            "item_id": "label:span1:bottom:1",
            "text": "3Y16",
            "member": None,
        },
        200,
    ),
    ("set-bars-list", "GET", LIST, None, 200),
    ("set-bars-beam", "GET", one("beam:B1"), None, 200),
    ("set-bars-target", "GET", bars("beam:B1", "label:span1:bottom:1"), None, 200),
    (
        "set-bars-b3",
        "POST",
        "commands",
        {
            "type": "set_drawing_bars",
            "drawing_id": "beam:B1",
            "item_id": "label:span1:bottom:1",
            "text": "3Y20",
            "member": "B3",
        },
        200,
    ),
    ("set-bars-b3-list", "GET", LIST, None, 200),
    ("set-bars-b3-beam", "GET", one("beam:B1"), None, 200),
    ("set-bars-b3-target", "GET", bars("beam:B1", "label:span1:bottom:1"), None, 200),
    (
        "scale-elevation",
        "POST",
        "commands",
        {"type": "set_view_scale", "drawing_id": "beam:B1", "view_id": "elevation", "scale": 100},
        200,
    ),
    ("scale-elevation-list", "GET", LIST, None, 200),
    ("scale-elevation-beam", "GET", one("beam:B1"), None, 200),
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


# Unit 6.5c-2: the print dialog checks every drawing (the list's order), then prints.
CHECK = "results/drawings/print-check"
ALL = ["beam:B1", "beam:B2", "slab:S1", "column:C1", "foundation:F1"]
STEPS.insert(
    [s[0] for s in STEPS].index("move-label-beam") + 1,
    ("print-check-clash", "POST", CHECK, {"drawing_ids": ALL, "paper": "A3"}, 200),
)
STEPS[[s[0] for s in STEPS].index("scale-elevation-beam") + 1 : 0] = [
    ("drawing-b2", "GET", one("beam:B2"), None, 200),
    ("dxf-b1", "GET", f"{one('beam:B1')}/dxf", None, 200),
    ("print-check", "POST", CHECK, {"drawing_ids": ALL, "paper": "A3"}, 200),
    ("print-check-a4", "POST", CHECK, {"drawing_ids": ALL, "paper": "A4"}, 200),
    (
        "status-construction",
        "POST",
        "commands",
        {"type": "set_drawing_title", "drawing_id": "beam:B2", "status": "FOR CONSTRUCTION"},
        200,
    ),
    ("status-construction-list", "GET", LIST, None, 200),
    ("print-check-construction", "POST", CHECK, {"drawing_ids": ALL, "paper": "A3"}, 200),
    (
        "print-pdf",
        "POST",
        "results/drawings.pdf",
        {"drawing_ids": ["beam:B1", "slab:S1", "column:C1", "foundation:F1"], "paper": "A3"},
        200,
    ),
    (
        "print-zip",
        "POST",
        "results/drawings.zip",
        {"drawing_ids": ["beam:B1", "slab:S1", "column:C1", "foundation:F1"]},
        200,
    ),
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
    items = {i["id"]: i for v in by_name["move-label-beam"]["views"] for i in v["items"]}
    label = items["label:span1:bottom:1"]
    assert label["moved"] and label["clash"] and label["at"] == [23.93, -30.0]
    moved = {i["id"]: i for v in by_name["move-dimension-beam"]["views"] for i in v["items"]}
    assert moved["dim:span1"]["text_at"] == [31.0, -41.0] and moved["dim:span1"]["text"] == "2500"
    after = {i["id"]: i for v in by_name["reset-label-beam"]["views"] for i in v["items"]}
    assert after["label:span1:bottom:1"]["at"] == [23.93, -27.0]
    assert by_name["edit-note-beam"]["engineer_notes"] == [{"id": "N1", "text": "Laps to BS 8666"}]
    assert by_name["delete-note-beam"]["engineer_notes"] == []
    assert by_name["bars-target"]["editable"] and by_name["bars-target"]["current"] == ""
    assert not by_name["bars-slab"]["editable"]
    assert by_name["set-bars-target"]["current"] == "3Y16"
    scaled = {v["id"]: v for v in by_name["scale-elevation-beam"]["views"]}
    assert (scaled["elevation"]["scale"], scaled["elevation"]["default_scale"]) == (100, 50)
    assert by_name["set-bars-b3"]["history"]["undo_label"] == "Change bottom bars, span 1 on B3"
    assert by_name["set-bars-list"]["drawings"][0]["out_of_date"] is True
    clash = {r["drawing_id"]: r for r in by_name["print-check-clash"]["drawings"]}
    assert clash["beam:B1"]["printable"] and clash["beam:B1"]["clashes"] >= 1
    assert all(r["printable"] and r["sheets"] >= 1 for r in clash.values())
    built = {r["drawing_id"]: r for r in by_name["print-check-construction"]["drawings"]}
    assert not built["beam:B2"]["printable"]
    assert "cannot be printed FOR CONSTRUCTION" in built["beam:B2"]["reason"]
    assert by_name["print-pdf"].startswith("application/pdf: ")
    assert by_name["dxf-b1"].startswith("application/dxf: ")
    assert by_name["print-zip"].startswith("application/zip: ")
    block = by_name["set-company-beam"]["title_block"]
    assert (block["number"], block["company"]) == ("S-101", "Metta Tech")


def test_recorded_session_is_current(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = _record(tmp_path, monkeypatch)
    if os.environ.get("UPDATE_UI_FIXTURES"):
        FIXTURE.write_text(json.dumps({"steps": steps}, indent=2) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == {"steps": steps}
