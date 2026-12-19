"""Slab plans (spec 26 step 1, unit 6.3b-1) of the designed 4-storey fixture on pads
(`detailing.test_column_runs`): floors grouped by identical reinforcement, labels with the
bar bending schedule's marks and the runs' counts and spacings, typical bars and range lines
where the runs lie, top-bar zones dimensioned from the support face, panel tags, no
overlapping texts, and no bar without a plan position.

Hand values (S1, the corner panel on L1: 6000 × 4500 between beams 230 wide, cover 25, Y10):
short-span bottom bars (B1) from the outer face of B1 less cover, 115 - 25 = 90 mm outside its
centre-line, to 12φ = 120 mm past B3's centre-line at y = 4500, drawn at mid-band x = 3000,
spread 165 … 5835 (50 mm from the beam faces); top bars over B3 to 1465 and 790 from its
centre-line: zones 1465 - 115 = 1350 and 790 - 115 = 675 from the face.

Regenerate the snapshot (after checking the change) with:
    UPDATE_SNAPSHOTS=1 pytest tests/drawings/test_slab_drawing.py
"""

import json
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from detailing.test_column_runs import designed, founded
from engine.codes import get_code
from engine.design.errors import DesignInputError
from engine.detailing.bbs import building_schedule
from engine.detailing.slab_runs import storey_slab_runs
from engine.drawings.scene import Dimension, Drawing, Polyline, overlaps
from engine.drawings.slab import placed, slab_drawings
from engine.model.geometry import Grid, GridLine
from engine.model.project import Project

SNAPSHOTS = Path(__file__).parent / "snapshots"
_LABEL = re.compile(r"(\d+)([RYHT])(\d+)-(S\d\d)-(\d+) ([TB][12](?:\+B[12])?)")


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


@pytest.fixture(scope="module")
def drawings(building: Project) -> dict[str, Drawing]:
    code = get_code(building.settings.code, building.settings.code_settings())
    return {d.id: d for d in slab_drawings(building, code)}


def items(d: Drawing, prefix: str) -> dict[str, object]:
    return {i.id: i for i in d.view("plan").items if i.id.startswith(prefix)}


def labels(d: Drawing) -> dict[str, str]:
    return {t.id: t.text for t in d.view("plan").texts() if t.id.startswith("label:")}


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
        slabs = set(runs)
        expected = {(r.mark, r.type_and_size) for r in rows if slabs & set(r.member_ids)}
        found = set()
        for key, text in labels(d).items():
            m = _LABEL.fullmatch(text)
            assert m is not None, text
            found.add((m.group(4), f"{m.group(2)}{m.group(3)}"))
            slab, location, role, n = key.removeprefix("label:").split(":")
            run = [r for r in runs[slab].runs if (r.location, r.role) == (location, role)][
                int(n) - 1
            ]
            assert (int(m.group(1)), float(m.group(5)), m.group(6)) == (
                run.count, run.spacing_mm, run.layer
            )  # fmt: skip
        assert found == expected, d.id


def test_every_run_has_a_bar_a_range_line_and_a_label(
    building: Project, drawings: dict[str, Drawing]
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    d = drawings["slab:L1"]
    bars = items(d, "bar:")
    total = sum(len(s.runs) for s in storey_slab_runs(building, code, "L1"))
    assert len(bars) == len(items(d, "range:")) == len(labels(d)) == total
    for key, bar in bars.items():
        assert isinstance(bar, Polyline)
        assert bar.dashed == (":top:" in key)  # top bars dashed, bottom and others solid


def test_hand_positions_and_top_zones(drawings: dict[str, Drawing]) -> None:
    d = drawings["slab:L1"]
    bar = items(d, "bar:S1:x_span:bottom:1")["bar:S1:x_span:bottom:1"]
    assert isinstance(bar, Polyline)
    assert [v for p in bar.points for v in p] == pytest.approx([30.0, -0.9, 30.0, 46.2])
    spread = items(d, "range:S1:x_span:bottom:1")["range:S1:x_span:bottom:1"]
    assert isinstance(spread, Polyline)
    assert [v for p in spread.points for v in p] == pytest.approx([1.65, 22.65, 58.35, 22.65])
    dims = {k: v.text for k, v in items(d, "dim:S1:edge_B3:").items() if isinstance(v, Dimension)}
    assert dims == {
        "dim:S1:edge_B3:top:1:far": "1350",
        "dim:S1:edge_B3:top:1:near": "1350",
        "dim:S1:edge_B3:top:2:far": "675",
        "dim:S1:edge_B3:top:2:near": "675",
    }


def test_panel_tags_and_outlines(drawings: dict[str, Drawing]) -> None:
    d = drawings["slab:L1"]
    tags = {t.id: t.text for t in d.view("plan").texts() if t.id.startswith("tag:")}
    assert tags == {f"tag:S{n}": f"S{n} – 150 thk" for n in (1, 2, 3, 4)}
    assert items(d, "beam:B1") and items(d, "column:C1")


def test_grid_lines_and_bubbles(building: Project) -> None:
    """The fixture has no grid: one added, lines A (x = 0) and 1 (y = 0)."""
    grid = Grid(
        id="G1", lines=(GridLine(label="A", axis="x", offset_mm=0.0),
                        GridLine(label="1", axis="y", offset_mm=0.0)),
    )  # fmt: skip
    with_grid = building.model_copy(update={"grids": (grid,)})
    code = get_code(building.settings.code, building.settings.code_settings())
    d = next(d for d in slab_drawings(with_grid, code) if d.id == "slab:L1")
    assert set(items(d, "grid:")) == {"grid:G1:A", "grid:G1:1"}
    bubbles = {t.id: t.text for t in d.view("plan").texts() if t.id.startswith("grid-label:")}
    assert bubbles == {
        "grid-label:G1:A:start": "A", "grid-label:G1:A:end": "A",
        "grid-label:G1:1:start": "1", "grid-label:G1:1:end": "1",
    }  # fmt: skip


def test_no_two_texts_overlap_and_ids_are_unique(drawings: dict[str, Drawing]) -> None:
    for d in drawings.values():
        texts = d.view("plan").texts()
        for n, a in enumerate(texts):
            for b in texts[n + 1 :]:
                assert not overlaps(a.box(), b.box()), (d.id, a.id, b.id)
        ids = [i.id for i in d.view("plan").items]
        assert len(ids) == len(set(ids)), d.id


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
