"""Column drawings (spec 26 step 1, unit 6.3b-2) of the drawing tests' building
(`drawings.fixtures`): identical columns grouped, labels with the bar bending schedule's
marks, every lap dimensioned as its runs, a section per lift whose bars or links change,
nothing a text overlaps or a line crosses, leaders within the cap, and a scene snapshot.

Hand values (C2 at L2: 300 × 300, cover 40, links φ8, 4Y20 + 4Y16 (the four extra Y16 for
the 8Y16 above), section at 1:20): corner bars at ±(150 - 40 - 8 - 20/2) = ±92 mm, ±4.6 on
paper, radius 10 mm, 0.5 on paper; the L2 lap from the kicker 75 mm above the L2 floor top at
+6.000 to the end of the L2 bars.

Regenerate the snapshot (after checking the change) with:
    UPDATE_SNAPSHOTS=1 pytest tests/drawings/test_column_drawing.py
"""

import json
import math
import os
import re
from pathlib import Path

import pytest

from drawings.fixtures import gridded_building
from engine.codes import get_code
from engine.detailing.bbs import building_schedule
from engine.detailing.column_runs import storey_column_runs
from engine.drawings.column import column_drawings
from engine.drawings.scene import Circle, Dimension, Drawing, Leader, Polyline, clashes
from engine.model.project import Project

SNAPSHOTS = Path(__file__).parent / "snapshots"
_LABEL = re.compile(r"(\d+)([RYHT])(\d+)-(C\d\d)(?:-(\d+)(?: \((\d+) near\))?)?")


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def drawings(building: Project) -> dict[str, Drawing]:
    code = get_code(building.settings.code, building.settings.code_settings())
    return {d.id: d for d in column_drawings(building, code)}


def labels(d: Drawing, view: str = "elevation") -> dict[str, str]:
    return {
        t.id: t.text
        for t in d.view(view).texts()
        if t.id.split(":")[0] == "label" or ":label:" in t.id
    }


def test_identical_columns_share_one_drawing(drawings: dict[str, Drawing]) -> None:
    assert {k: d.title for k, d in drawings.items()} == {
        "column:C1": "C1, C3, C7, C9 (L1–L4)",
        "column:C2": "C2, C8 (L1–L4)",
        "column:C4": "C4, C6 (L1–L4)",
        "column:C5": "C5 (L1–L4)",
    }
    assert "DO NOT SCALE – use figured dimensions." in drawings["column:C1"].notes


def test_marks_equal_the_schedule_and_links_their_design(
    building: Project, drawings: dict[str, Drawing]
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    rows = building_schedule(building, code).rows
    for d in drawings.values():
        first = d.members[0]
        expected = {(r.mark, r.type_and_size) for r in rows if first in r.member_ids}
        found = set()
        for key, text in labels(d).items():
            m = _LABEL.fullmatch(text)
            assert m is not None, text
            found.add((m.group(4), f"{m.group(2)}{m.group(3)}"))
            assert (m.group(5) is not None) == (":link:" in key), key
        assert found == expected, d.id
    c2 = labels(drawings["column:C2"])
    assert c2["label:L2:link:1"] == "14Y8-C03-225"  # φ8 @ 225 at L2 (the stored design)


def test_every_run_drawn_and_every_lap_dimensioned(
    building: Project, drawings: dict[str, Drawing]
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    runs = next(r for r in storey_column_runs(building, code) if r.column_id == "C2").runs
    d = drawings["column:C2"]
    items = {i.id: i for i in d.view("elevation").items}
    bars = [r for r in runs if r.role != "link"]
    assert len([k for k in items if k.startswith("bar:")]) == 2 * len(bars)  # both faces
    kicker = building.settings.column_detailing.kicker_mm
    tops = {s.id: s.level_mm + s.height_mm for s in building.storeys}
    for storey in ("L1", "L2", "L3"):
        z0 = tops[storey] + kicker
        ends = [r.z_end_mm for r in bars if r.storey_id == storey and r.z_end_mm > z0]
        dim = items[f"dim:lap:{storey}"]
        assert isinstance(dim, Dimension) and dim.text == f"{max(ends) - z0:.0f}"
    assert {k: v.text for k, v in items.items() if isinstance(v, Dimension)} == {
        "dim:lap:L1": "584", "dim:lap:L2": "818", "dim:lap:L3": "584",
        "dim:lap:starters": "584",
    }  # fmt: skip
    levels = {k: v.text for k, v in items.items() if k.startswith("level:")}  # type: ignore[union-attr]
    assert levels == {
        "level:L1": "+3.000", "level:L2": "+6.000", "level:L3": "+9.000", "level:L4": "+12.000"
    }  # fmt: skip
    starter = items["bar:L1:starter:1:right"]
    assert isinstance(starter, Polyline) and len(starter.points) == 3  # the foot on the mat


def test_a_section_for_each_lift_that_changes(drawings: dict[str, Drawing]) -> None:
    c2 = drawings["column:C2"]
    assert [(v.id, v.title) for v in c2.views[1:]] == [
        ("section:L1", "A–A (L1)"),
        ("section:L2", "B–B (L2)"),
        ("section:L3", "C–C (L3)"),
        ("section:L4", "D–D (L4)"),
    ]
    assert [v.id for v in drawings["column:C5"].views[1:]] == ["section:L1", "section:L2"]
    bars = [i for i in c2.view("section:L2").items if isinstance(i, Circle)]
    assert len(bars) == 8
    corners = sorted(
        (round(c.centre[0], 3), round(c.centre[1], 3)) for c in bars if c.radius_mm == 0.5
    )
    assert corners == [(-4.6, -4.6), (-4.6, 4.6), (4.6, -4.6), (4.6, 4.6)]  # the 4Y20
    assert set(labels(c2, "section:L2").values()) == {"4Y20-C10", "4Y16-C09", "14Y8-C03-225"}


def test_nothing_overlaps_and_leaders_are_capped(drawings: dict[str, Drawing]) -> None:
    for d in drawings.values():
        for view in d.views:
            assert clashes(view) == [], (d.id, view.id)
        for leader in (i for i in d.view("elevation").items if isinstance(i, Leader)):
            assert math.dist(leader.points[0], leader.points[-1]) <= 25.0 + 1e-9, leader.id
        ids = [i.id for v in d.views for i in v.items]
        assert len(ids) == len(set(ids)), d.id


def test_out_of_date_flag(building: Project) -> None:
    c2 = next(r for r in building.results if r.element_id == "C2")
    stale = building.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "out_of_date"}) if r is c2 else r
                for r in building.results
            )
        }
    )
    code = get_code(building.settings.code, building.settings.code_settings())
    flags = {d.id: d.out_of_date for d in column_drawings(stale, code)}
    assert flags["column:C2"] and not flags["column:C1"]


def test_scene_matches_the_snapshot(drawings: dict[str, Drawing]) -> None:
    actual = json.dumps(drawings["column:C2"].to_json(), indent=1, ensure_ascii=False) + "\n"
    path = SNAPSHOTS / "column_C2.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_SNAPSHOTS=1"
    assert actual == path.read_text(encoding="utf-8")


def test_floor_stubs_end_in_break_lines(drawings: dict[str, Drawing]) -> None:
    """Each floor stub's outer end is drawn cut short: a zig-zag along it (founder)."""
    drawing = drawings["column:C2"]
    floors = [i for i in drawing.view("elevation").items if i.id.startswith("floor:")]
    assert floors
    for item in floors:
        assert isinstance(item, Polyline) and item.closed and len(item.points) == 8
        xs = [round(p[0], 6) for p in item.points]
        edges = {x for x in xs if xs.count(x) >= 2}  # the two straight ends
        outer = max(edges, key=abs)  # the outer end, away from the column
        on_outer = [p for p in item.points if abs(abs(p[0]) - abs(outer)) < 1.3]
        assert len(on_outer) == 6  # the cut end carries the zig
