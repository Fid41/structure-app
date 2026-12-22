"""Pad and strip footing drawings (spec 26 step 1, unit 6.3b-3) of the drawing tests'
building (`drawings.fixtures`, pads at a founding depth of 1.8 m) and the strip tests' wall
(`design.test_strip.long_wall`, loaded with 300 kN/m so its strip is wider than the wall).

Hand check, F1 (1700 × 1700 × 300, column 300 × 300, cover 50, Y12 both ways):
- clear across = 1700 - 2 × 50 - 12 = 1588; the bar ends ±794 from the centre.
- bars along x (d 244, the outer layer B1): middle zone c + 3d = 300 + 732 = 1032 (BS 8110
  cl. 3.11.3.2) → ⌊1032 / 250⌋ + 1 = 5 @ 250, at ±500; each side 1588 / 2 - 500 = 294 →
  ⌈294 / 300⌉ = 1 bar, at ±794 (the cover bar): 2 outside, 7 in all.
- bars along y (d 232, the inner layer B2): zone 300 + 696 = 996 → 4 @ 250, at ±375; each
  side 794 - 375 = 419 → ⌈419 / 300⌉ = 2 bars, at -794 and -794 + 419 / 2 = -584.5 (and
  mirrored): 4 outside, 8 in all.
- every bar straight: (1700 - 300) / 2 - 50 = 650 beyond the column face ≥ the anchorage at
  the bars' force (404 / 406 mm), cut 1700 - 100 = 1600.
- the starters' foot on the mat: underside 0 - 1800 = -1.800, foot 50 + 12 + 12 = 74 above
  it (the run's level -1726), top of the pad -1.500.

Regenerate the snapshot (after checking the change) with:
    UPDATE_SNAPSHOTS=1 pytest tests/drawings/test_foundation_drawing.py
"""

import json
import math
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from design.test_strip import long_wall
from design.test_two_column_footings import two_column
from detailing.test_column_runs import designed
from drawings.fixtures import gridded_building
from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.detailing import footing_runs as fr
from engine.detailing.bbs import bar_marks, building_schedule
from engine.detailing.column_runs import ColumnRunCache, column_runs
from engine.drawings import foundation as fd
from engine.drawings.scene import Circle, Dimension, Drawing, Leader, Polyline, clashes
from engine.model.elements import Column, Foundation
from engine.model.project import Project

SNAPSHOTS = Path(__file__).parent / "snapshots"
_LABEL = re.compile(r"(\d+)([RYHT])(\d+)-([CF]\d\d)(?:-(\d+))?(?: ([BT][12]))?")


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def strip_building() -> Project:
    return designed(long_wall(300.0))


@pytest.fixture(scope="module")
def combined_building() -> Project:
    return designed(two_column("combined"))


@pytest.fixture(scope="module")
def strap_building() -> Project:
    return designed(two_column("strap"))


def drawings_of(p: Project) -> dict[str, Drawing]:
    code = get_code(p.settings.code, p.settings.code_settings())
    return {d.id: d for d in fd.foundation_drawings(p, code)}


@pytest.fixture(scope="module")
def pads(building: Project) -> dict[str, Drawing]:
    return drawings_of(building)


@pytest.fixture(scope="module")
def strips(strip_building: Project) -> dict[str, Drawing]:
    return drawings_of(strip_building)


def labels(d: Drawing, view: str) -> dict[str, str]:
    return {
        t.id.removeprefix(f"{view}:"): t.text
        for t in d.view(view).texts()
        if t.id.startswith(f"{view}:label:")
    }


def test_identical_pads_share_one_drawing(pads: dict[str, Drawing]) -> None:
    assert {k: d.title for k, d in pads.items()} == {
        "foundation:F1": "F1, F3, F7, F9",
        "foundation:F2": "F2, F8",
        "foundation:F4": "F4, F6",
        "foundation:F5": "F5",
    }
    f1 = pads["foundation:F1"]
    assert [(v.id, v.title, v.scale) for v in f1.views] == [
        ("plan", "Plan", 25),
        ("section:x", "A–A (along x)", 25),
        ("section:y", "B–B (along y)", 25),
    ]
    assert "DO NOT SCALE – use figured dimensions." in f1.notes


@pytest.mark.parametrize("which", ["building", "combined_building", "strap_building"])
def test_marks_equal_the_schedule(which: str, request: pytest.FixtureRequest) -> None:
    building: Project = request.getfixturevalue(which)
    code = get_code(building.settings.code, building.settings.code_settings())
    rows = building_schedule(building, code).rows
    marks = bar_marks(building, code)
    for d in drawings_of(building).values():
        first = d.members[0]
        footing = next(f for f in building.elements if isinstance(f, Foundation) and f.id == first)
        columns = [
            c for c in building.elements if isinstance(c, Column) and c.id in footing.supports
        ]
        expected = {(r.mark, r.type_and_size) for r in rows if first in r.member_ids}
        starters = {
            (marks.of("column", r.letter, r.shape), f"{r.letter}{r.shape.bar_mm:g}")
            for column in columns
            for r in column_runs(building, code, column).runs
            if r.role == "starter"
        }
        found = set()
        for view in d.views:
            for text in labels(d, view.id).values():
                m = _LABEL.fullmatch(text)
                assert m is not None, text
                found.add((m.group(4), f"{m.group(2)}{m.group(3)}"))
        assert found == expected | starters, d.id


def test_f1_bands_counts_and_starter_foot_by_hand(pads: dict[str, Drawing]) -> None:
    f1 = pads["foundation:F1"]
    assert sorted(labels(f1, "plan").values()) == [
        "2Y12-F01-300 B1",
        "4Y12-F01-250 B2",
        "4Y12-F01-300 B2",
        "5Y12-F01-250 B1",
    ]
    k = 1 / 25
    # section A–A cuts the bars along y (B2) as dots: 8 at their hand positions
    dots = sorted(
        round(i.centre[0] / k, 1)
        for i in f1.view("section:x").items
        if isinstance(i, Circle) and ":0:bottom:y:" in i.id
    )
    assert dots == [-794.0, -584.5, -375.0, -125.0, 125.0, 375.0, 584.5, 794.0]
    cut_x = sorted(
        round(i.centre[0] / k, 1)
        for i in f1.view("section:y").items
        if isinstance(i, Circle) and ":0:bottom:x:" in i.id
    )
    assert cut_x == [-794.0, -500.0, -250.0, 0.0, 250.0, 500.0, 794.0]
    # straight bars: no legs, none dimensioned
    for view in ("section:x", "section:y"):
        items = {i.id: i for i in f1.view(view).items}
        assert not any(":dim:leg:" in key for key in items)
        foot = items[f"{view}:dim:starter_foot"]
        assert isinstance(foot, Dimension) and foot.text == "74"  # 50 + 12 + 12
        levels = sorted(t.text for t in f1.view(view).texts() if ":level:" in t.id)
        assert levels == ["\u22121.500", "\u22121.800"]  # true minus (drawing convention)
        dims = {i.id: i.text for i in items.values() if isinstance(i, Dimension)}
        assert dims[f"{view}:dim:span"] == "1700" and dims[f"{view}:dim:h"] == "300"


def test_strip_plan_per_distinct_segment_and_legs(
    strip_building: Project, strips: dict[str, Drawing]
) -> None:
    (d,) = strips.values()
    assert d.title == "F1"
    assert [(v.id, v.title, v.scale) for v in d.views] == [
        ("plan:1", "Plan, W1 segment 1 (typ. to segment 2)", 50),
        ("section:y", "A–A (across W1)", 25),
    ]
    code = get_code(strip_building.settings.code, strip_building.settings.code_settings())
    (runs,) = fr.footing_runs(strip_building, code)
    across = next(r for r in runs.runs if r.role == "bottom" and r.segment == 0)
    legs = {i.text for i in d.view("section:y").items if ":dim:leg:" in i.id}  # type: ignore[union-attr]
    assert legs == {f"{across.shape.dims['C']:g}"}  # capped at h - 2c = 200
    assert len(d.warnings) == len(set(d.warnings)) == 1  # one per footing, not per segment
    assert sorted(labels(d, "section:y").values()) == sorted(labels(d, "plan:1").values())


@pytest.mark.parametrize(
    "which", ["building", "strip_building", "combined_building", "strap_building"]
)
def test_nothing_overlaps_and_leaders_are_capped(
    which: str, request: pytest.FixtureRequest
) -> None:
    found = drawings_of(request.getfixturevalue(which))
    for d in found.values():
        for view in d.views:
            assert clashes(view) == [], (d.id, view.id)
            for leader in (i for i in view.items if isinstance(i, Leader)):
                assert math.dist(leader.points[0], leader.points[-1]) <= 25.0 + 1e-9
        ids = [i.id for v in d.views for i in v.items]
        assert len(ids) == len(set(ids)), d.id


def test_a_run_without_a_position_is_an_error(
    building: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    real = fr.footing_runs(building, code)
    first = real[0].runs[0]
    for bad in (
        replace(first, layer=""),
        replace(first, along_mm=None),
        replace(first, bands_mm=()),
    ):
        broken = tuple(replace(r, runs=(bad, *r.runs[1:])) if r is real[0] else r for r in real)
        monkeypatch.setattr(fd, "footing_runs", lambda *_: broken)  # noqa: B023
        # refused on its own with the reason (founder, 6.4a-2), never drawn at a default origin
        builder = fd.foundation_builders(
            building, code, bar_marks(building, code), ColumnRunCache(building, code)
        )[0]
        assert "bar run has no position" in builder.head().reason
        with pytest.raises(DesignInputError, match="bar run has no position"):
            builder.drawing()


def test_out_of_date_flag(building: Project) -> None:
    stale = building.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "out_of_date"}) if r.element_id == "F5" else r
                for r in building.results
            )
        }
    )
    flags = {k: d.out_of_date for k, d in drawings_of(stale).items()}
    assert flags["foundation:F5"] and not flags["foundation:F1"]


def test_scene_matches_the_snapshot(pads: dict[str, Drawing]) -> None:
    actual = json.dumps(pads["foundation:F1"].to_json(), indent=1, ensure_ascii=False) + "\n"
    path = SNAPSHOTS / "foundation_F1.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_SNAPSHOTS=1"
    assert actual == path.read_text(encoding="utf-8")


def footing_drawing(p: Project, kind: str) -> tuple[Drawing, fr.FootingRuns]:
    footing = next(f for f in p.elements if isinstance(f, Foundation) and f.foundation_type == kind)
    code = get_code(p.settings.code, p.settings.code_settings())
    runs = next(r for r in fr.footing_runs(p, code) if r.foundation_id == footing.id)
    return drawings_of(p)[f"foundation:{footing.id}"], runs


def test_combined_views_legs_at_their_end_and_band_dots(combined_building: Project) -> None:
    # C1 + C2 combined, 6300 × 1300 × 800, C1 157 mm from the left end (left end at x -157
    # from C1): bottom and top bars along it have their leg at C1's end only (shape 11)
    d, runs = footing_drawing(combined_building, "combined")
    assert [(v.id, v.title, v.scale) for v in d.views] == [
        ("plan", "Plan", 50),
        ("section:x", "A–A (along the footing)", 50),
        ("section:y:C1", "B–B (across at C1)", 25),
        ("section:y:C2", "C–C (across at C2)", 25),
    ]
    along = {r.role: r for r in runs.runs if r.axis == "along"}
    assert along["bottom"].legs_mm == (along["bottom"].shape.dims["B"], 0.0)
    assert along["top"].legs_mm == (along["top"].shape.dims["B"], 0.0)
    a_a = {i.id: i for i in d.view("section:x").items}
    start = {
        key.removeprefix("section:x:"): item.text
        for key, item in a_a.items()
        if key.endswith(":start") and isinstance(item, Dimension)
    }
    assert start == {
        "dim:leg:0:bottom:along:1:start": f"{along['bottom'].shape.dims['B']:.0f}",
        "dim:leg:0:top:along:1:start": f"{along['top'].shape.dims['B']:.0f}",
    }
    assert not any(k.startswith("section:x:dim:leg:") and not k.endswith(":start") for k in a_a)
    # bars across, cut in A–A as dots: every bar of each band (5, 9 and the rest 7 + 3)
    across = [r for r in runs.runs if r.axis == "across"]
    assert [r.band_counts or (r.count,) for r in across] == [(5,), (9,), (7, 3)]
    for n, r in enumerate(across):
        dots = [k for k in a_a if k.startswith(f"section:x:dot:0:bottom:across:{n + 1}:")]
        assert len(dots) == r.count
    # each cut across a column draws its own band as a line, legs 190 both ends
    for view, n in (("section:y:C1", 1), ("section:y:C2", 2)):
        items = {i.id for i in d.view(view).items}
        assert f"{view}:bar:0:bottom:across:{n}" in items
        assert f"{view}:bar:0:bottom:across:{3 - n}" not in items


def test_strap_views_layers_and_links(strap_building: Project) -> None:
    # C4 at the -y boundary strapped to C5 4500 away: boundary pad 2450 × 2450 × 350 flush
    # at the boundary (C4's centre 150 from its edge), interior pad 3050 × 3050 × 500, strap
    # beam 300 × 700 with 4Y25 / 3Y25 (2 layers) top, 4Y12 bottom, links φ10 @ 75 (55)
    d, runs = footing_drawing(strap_building, "strap")
    assert [(v.id, v.title, v.scale) for v in d.views] == [
        ("plan", "Plan", 50),
        ("section:x", "A–A (along the footing)", 50),
        ("section:y:C4", "B–B (across at C4)", 25),
        ("section:y:C5", "C–C (across at C5)", 25),
    ]
    plan = {i.id for i in d.view("plan").items}
    assert {"plan:outline:boundary", "plan:outline:beam", "plan:outline:interior"} <= plan
    beam = {(r.role, r.layer, r.count) for r in runs.runs if r.block == "beam"}
    assert beam == {("top", "T1", 4), ("top", "T2", 3), ("bottom", "B1", 4), ("link", "L", 55)}
    a_a = d.view("section:x")
    legs = [i for i in a_a.items if i.id.startswith("section:x:leg:0:link:strap:1:")]
    assert len(legs) == 55  # the links' legs, one per link
    lines = {i.id: i for i in a_a.items if isinstance(i, Polyline)}
    k = 1 / 50
    # top layers 700 - 50 - 10 - 12.5 = 627.5 and 627.5 - 25 - 25 = 577.5 (layer gap 25)
    t1 = lines["section:x:bar:0:top:strap:1"].points[1][1]
    t2 = lines["section:x:bar:0:top:strap:2"].points[1][1]
    assert (round(t1 / k, 1), round(t2 / k, 1)) == (627.5, 577.5)
    # the beam's outline stops at the pads (one piece of concrete with them)
    assert "section:x:outline:beam:top" in lines and "section:x:outline:beam" not in lines


def test_top_bars_dashed_and_offset_in_plan_and_the_turned_in_note(
    combined_building: Project, strap_building: Project, pads: dict[str, Drawing]
) -> None:
    d, _ = footing_drawing(combined_building, "combined")
    plan = {i.id: i for i in d.view("plan").items if isinstance(i, Polyline)}
    bottom, top = plan["plan:bar:0:bottom:along:1"], plan["plan:bar:0:top:along:1"]
    assert top.dashed and not bottom.dashed
    # the same band across (1300 - 100 - 20 = 1180 between the end bars): bottom at 0.3 of
    # it, top at 0.6 → 0.3 × 1180 = 354 mm apart, 7.08 mm at 1:50
    assert top.points[0][1] - bottom.points[0][1] == pytest.approx(354 / 50)
    assert "5Y20-F07-300 T1" in labels(d, "plan").values()
    note = "Starter feet at boundary columns turned inwards."
    assert note in d.notes and "In plan, top bars dashed." in d.notes  # C1 157 from the end
    strap, _ = footing_drawing(strap_building, "strap")
    assert note in strap.notes  # C4 flush at the boundary
    for pad in pads.values():
        assert note not in pad.notes and "In plan, top bars dashed." not in pad.notes
