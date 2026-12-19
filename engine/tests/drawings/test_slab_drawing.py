"""Slab plans (spec 26 step 1, unit 6.3b-1 and its readability fix) of the drawing tests'
building (`drawings.fixtures`: the designed 4-storey fixture with grid G1): floors grouped by
identical reinforcement, labels with the bar bending schedule's marks and the runs' counts
and spacings, one label per torsion corner, typical bars and range lines where the runs lie,
top-bar zones dimensioned from the support face, panel tags on their panels, the grid with
its bubbles, nothing a text overlaps or a line crosses, and no bar without a plan position.

Hand values (S1, the corner panel on L1: 6000 × 4500 between beams 230 wide, cover 25, Y10):
short-span bottom bars (B1) from the outer face of B1 less cover, 115 - 25 = 90 mm outside
its centre-line, to 12φ = 120 mm past B3's centre-line at y = 4500, the typical bar drawn
0.3 along its band 165 … 5835 (50 mm from the beam faces): x = 165 + 0.3 × 5670 = 1866 mm,
its range line 0.6 along the bar: y = -90 + 0.6 × 4710 = 2736 mm; top bars over B3 to 1465
and 790 from its centre-line: zones 1465 - 115 = 1350 and 790 - 115 = 675 from the face.

Regenerate the snapshot (after checking the change) with:
    UPDATE_SNAPSHOTS=1 pytest tests/drawings/test_slab_drawing.py
"""

import json
import math
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from drawings.fixtures import gridded_building
from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.detailing.bbs import building_schedule
from engine.detailing.slab_runs import SlabBarRun, storey_slab_runs
from engine.drawings.scene import Circle, Dimension, Drawing, Item, Leader, Polyline, clashes
from engine.drawings.slab import placed, slab_drawings
from engine.model.project import Project

SNAPSHOTS = Path(__file__).parent / "snapshots"
_LABEL = re.compile(r"(\d+)([RYHT])(\d+)-(S\d\d)-(\d+) ([TB][12](?:\+B[12])?)")


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def drawings(building: Project) -> dict[str, Drawing]:
    code = get_code(building.settings.code, building.settings.code_settings())
    return {d.id: d for d in slab_drawings(building, code)}


def items(d: Drawing, prefix: str) -> dict[str, Item]:
    return {i.id: i for i in d.view("plan").items if i.id.startswith(prefix)}


def labels(d: Drawing) -> dict[str, str]:
    """Every label's full text (a mark-only label read through the bar key)."""
    key = dict(d.bar_key)
    return {
        t.id: key.get(t.text, t.text) for t in d.view("plan").texts() if t.id.startswith("label:")
    }


def names(run: SlabBarRun, parts: list[str]) -> bool:
    """Whether a label part names the run's count, spacing and layer."""
    return any(
        (m := _LABEL.fullmatch(p)) is not None
        and (int(m.group(1)), float(m.group(5)), m.group(6))
        == (run.count, run.spacing_mm, run.layer)
        for p in parts
    )


def test_identical_floors_share_one_plan(drawings: dict[str, Drawing]) -> None:
    assert {k: d.title for k, d in drawings.items()} == {
        "slab:L1": "Slab plan L1–L2 (typical)",
        "slab:L3": "Slab plan L3",
        "slab:L4": "Slab plan L4",
    }
    first = drawings["slab:L1"]
    assert len(first.members) == 8 and first.view("plan").scale == 100
    assert "DO NOT SCALE – use figured dimensions." in first.notes


def test_marks_counts_and_spacings_equal_the_schedule_and_runs(
    building: Project, drawings: dict[str, Drawing]
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    rows = building_schedule(building, code).rows
    for d in drawings.values():
        storey = d.id.removeprefix("slab:")
        runs = {s.slab_id: s for s in storey_slab_runs(building, code, storey)}
        expected = {(r.mark, r.type_and_size) for r in rows if set(runs) & set(r.member_ids)}
        found = set()
        for key, text in labels(d).items():
            slab, location, role, *n = key.removeprefix("label:").split(":")
            same = [r for r in runs[slab].runs if (r.location, r.role) == (location, role)]
            parts = text.split(" / ")
            if role == "torsion":  # a typical corner, naming every run of it
                assert not n and all(names(r, parts) for r in same), text
            else:
                assert len(parts) == 1 and names(same[int(n[0]) - 1], parts), text
            for part in parts:
                m = _LABEL.fullmatch(part)
                assert m is not None, part
                found.add((m.group(4), f"{m.group(2)}{m.group(3)}"))
        assert found == expected, d.id


def test_every_run_drawn_and_one_typical_torsion_corner(
    building: Project, drawings: dict[str, Drawing]
) -> None:
    """Torsion mats are drawn at every corner but labelled at one typical corner per distinct
    mark set, with the general note (founder)."""
    code = get_code(building.settings.code, building.settings.code_settings())
    d = drawings["slab:L1"]
    runs = [r for s in storey_slab_runs(building, code, "L1") for r in s.runs]
    torsion = sum(r.role == "torsion" for r in runs)
    bars = items(d, "bar:")
    assert len(bars) == len(items(d, "range:")) == len(runs)
    corners = {k: v for k, v in labels(d).items() if ":torsion" in k}
    sets = {frozenset(v.split(" / ")) for v in corners.values()}
    assert len(corners) == len(sets) == 3  # three distinct torsion mark sets on L1
    assert len(labels(d)) == len(runs) - torsion + len(sets)
    assert corners["label:S1:corner_B1_B9:torsion"] == "8Y10-S09-300 T1+B1 / 8Y10-S10-300 T2+B2"
    assert "Torsion reinforcement at all discontinuous corners as typical detail." in d.notes
    for key, bar in bars.items():
        assert isinstance(bar, Polyline)
        assert bar.dashed == (":top:" in key)  # top bars dashed, bottom and others solid


def test_hand_positions_and_top_zones(drawings: dict[str, Drawing]) -> None:
    d = drawings["slab:L1"]
    bar = items(d, "bar:S1:x_span:bottom:1")["bar:S1:x_span:bottom:1"]
    assert isinstance(bar, Polyline)
    assert [v for p in bar.points for v in p] == pytest.approx([18.66, -0.9, 18.66, 46.2])
    spread = items(d, "range:S1:x_span:bottom:1")["range:S1:x_span:bottom:1"]
    assert isinstance(spread, Polyline)
    assert [v for p in spread.points for v in p] == pytest.approx([1.65, 27.36, 58.35, 27.36])
    dims = {k: v.text for k, v in items(d, "dim:S1:edge_B3:").items() if isinstance(v, Dimension)}
    assert dims == {
        "dim:S1:edge_B3:top:1:far": "1350",
        "dim:S1:edge_B3:top:1:near": "1350",
        "dim:S1:edge_B3:top:2:far": "675",
        "dim:S1:edge_B3:top:2:near": "675",
    }


def test_panel_tags_sit_on_their_panels(drawings: dict[str, Drawing]) -> None:
    d = drawings["slab:L1"]
    tags = {t.id: t for t in d.view("plan").texts() if t.id.startswith("tag:")}
    assert {k: t.text for k, t in tags.items()} == {
        f"tag:S{n}": f"S{n} – 150 thk" for n in (1, 2, 3, 4)
    }
    # panel centres on paper at 1:100: S1 (30, 22.5), S2 (30, 67.5), S3 (90, 22.5), S4 (90, 67.5)
    centres = {"tag:S1": (30.0, 22.5), "tag:S2": (30.0, 67.5), "tag:S3": (90.0, 22.5),
               "tag:S4": (90.0, 67.5)}  # fmt: skip
    for k, t in tags.items():
        x0, y0, x1, y1 = t.box()
        assert [(x0 + x1) / 2, (y0 + y1) / 2] == pytest.approx(list(centres[k]))
    assert not items(d, "leader:tag")
    assert items(d, "beam:B1") and items(d, "column:C1")


def test_grid_lines_and_bubbles(drawings: dict[str, Drawing]) -> None:
    """Grid G1 (lines A, B, C at x = 0, 6000, 12000; 1, 2, 3 at y = 0, 4500, 9000): drawn
    through the plan, overhanging 1500 mm, a 3 mm bubble at each end with its label."""
    d = drawings["slab:L1"]
    lines = items(d, "grid:G1:")
    assert set(lines) == {f"grid:G1:{n}" for n in "ABC123"}
    a = lines["grid:G1:A"]
    assert isinstance(a, Polyline)
    assert [v for p in a.points for v in p] == pytest.approx([0.0, -15.0, 0.0, 105.0])
    bubble = items(d, "grid-bubble:G1:A:start")["grid-bubble:G1:A:start"]
    assert isinstance(bubble, Circle) and not bubble.filled
    assert list(bubble.centre) == pytest.approx([0.0, -18.0]) and bubble.radius_mm == 3.0
    bubbles = {t.id: t.text for t in d.view("plan").texts() if t.id.startswith("grid-label:")}
    assert len(bubbles) == 12 and bubbles["grid-label:G1:2:end"] == "2"


def test_nothing_overlaps_and_ids_are_unique(drawings: dict[str, Drawing]) -> None:
    """No label, tag, dimension figure or bubble label overlaps another text or is crossed by
    a bar, outline, grid, range or dimension line (apart from its own leader or line)."""
    for d in drawings.values():
        view = d.view("plan")
        assert clashes(view) == [], d.id
        ids = [i.id for i in view.items]
        assert len(ids) == len(set(ids)), d.id


def test_leaders_are_capped_and_mark_only_labels_are_keyed(drawings: dict[str, Drawing]) -> None:
    """No leader longer than 25 mm on paper; a label that finds no room within that is its
    mark only ("S07 T1") with a bar key row naming the full label; more than 3 of them on a
    plan: "1:50 recommended" (founder)."""
    for d in drawings.values():
        view = d.view("plan")
        for leader in (i for i in view.items if isinstance(i, Leader)):
            assert math.dist(leader.points[0], leader.points[-1]) <= 25.0 + 1e-9, leader.id
        key = dict(d.bar_key)
        shown = [t.text for t in view.texts() if t.id.startswith("label:")]
        short = [s for s in shown if not _LABEL.fullmatch(s.split(" / ")[0])]
        assert set(short) == set(key), d.id  # every mark-only label has a key row
        for s in short:
            assert all(re.fullmatch(r"S\d\d [TB][12](?:\+B[12])?", p) for p in s.split(" / "))
            assert key[s].split(" / ")[0].split("-")[1] == s.split(" ")[0]  # same mark
        warned = any("1:50 recommended" in w for w in d.warnings)
        assert warned == (len(key) > 3), d.id
    assert len(drawings["slab:L3"].bar_key) == 4  # L3: four mark-only labels, warned


def test_a_run_without_a_plan_position_is_an_error(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    run = storey_slab_runs(building, code, "L1")[0].runs[0]
    for missing in ({"direction": None}, {"band": None}, {"spacing_mm": None}, {"layer": ""}):
        with pytest.raises(DesignInputError, match="S1 x_span: bar run has no plan position"):
            placed(replace(run, **missing))


def test_scene_matches_the_snapshot(drawings: dict[str, Drawing]) -> None:
    actual = json.dumps(drawings["slab:L1"].to_json(), indent=1, ensure_ascii=False) + "\n"
    path = SNAPSHOTS / "slab_L1.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_SNAPSHOTS=1"
    assert actual == path.read_text(encoding="utf-8")
