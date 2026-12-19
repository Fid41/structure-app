"""Beam drawings (spec 26 step 1, unit 6.3a-1) of the designed 4-storey fixture on pads
(`detailing.test_column_runs`): groups of identical lines, labels with the bar bending
schedule's marks, every run's extent dimensioned, no overlapping texts, semantic ids that
survive a re-design, and a scene snapshot.

Regenerate the snapshot (after checking the change) with:
    UPDATE_SNAPSHOTS=1 pytest tests/drawings/test_beam_drawing.py
"""

import json
import os
import re
from pathlib import Path

import pytest

from detailing.test_column_runs import designed, founded
from engine.codes import get_code
from engine.detailing.bbs import building_schedule
from engine.drawings.beam import beam_drawings
from engine.drawings.scene import Dimension, Drawing, Text, overlaps
from engine.model import commands as cmd
from engine.model.project import Project

SNAPSHOTS = Path(__file__).parent / "snapshots"
_LABEL = re.compile(r"(\d+)([RYHT])(\d+)-([A-Z]\d\d)(?:-(\d+))?")


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


@pytest.fixture(scope="module")
def drawings(building: Project) -> tuple[Drawing, ...]:
    return beam_drawings(
        building, get_code(building.settings.code, building.settings.code_settings())
    )


def labels(d: Drawing) -> dict[str, str]:
    return {t.id: t.text for t in d.view("elevation").texts() if t.id.startswith("label:")}


def test_identical_lines_share_one_drawing(drawings: tuple[Drawing, ...]) -> None:
    titles = {d.id: d.title for d in drawings}
    assert titles["beam:B1+B2"] == "B1+B2 (typ. L1–L3)"
    assert titles["beam:B39+B40"] == "B39+B40 (L4)"
    members = [m for d in drawings for m in d.members]
    assert len(members) == len(set(members)) == 24  # 6 lines a storey × 4 storeys
    first = next(d for d in drawings if d.id == "beam:B1+B2")
    assert first.members[0] == "B1+B2" and not first.out_of_date and not first.provisional_marks
    assert "DO NOT SCALE – use figured dimensions." in first.notes


def test_marks_equal_the_bar_bending_schedule(
    building: Project, drawings: tuple[Drawing, ...]
) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    rows = building_schedule(building, code).rows
    for d in drawings:
        beams = set(d.members[0].split("+"))
        expected = {(r.mark, r.type_and_size) for r in rows if beams & set(r.member_ids)}
        found = set()
        for text in labels(d).values():
            m = _LABEL.fullmatch(text)
            assert m is not None, text
            found.add((m.group(4), f"{m.group(2)}{m.group(3)}"))
        assert found == expected, d.id


def test_every_bar_run_is_labelled_and_its_extent_dimensioned(
    drawings: tuple[Drawing, ...],
) -> None:
    for d in drawings:
        items = d.view("elevation").items
        bars = {i.id.removeprefix("bar:") for i in items if i.id.startswith("bar:")}
        dims = {i.id.removeprefix("dim:"): i for i in items if isinstance(i, Dimension)}
        assert bars, d.id
        for key in bars:
            assert f"label:{key}" in labels(d) and f"leader:{key}" in {i.id for i in items}
            dim = dims[key]
            k = 50  # 1:50
            assert dim.text == f"{(dim.end[0] - dim.start[0]) * k:.0f}"


def test_no_two_texts_overlap(drawings: tuple[Drawing, ...]) -> None:
    for d in drawings:
        for view in d.views:
            texts = view.texts()
            for a, x in enumerate(texts):
                for y in texts[a + 1 :]:
                    assert not overlaps(x.box(), y.box()), (d.id, x.id, y.id)


def test_ids_are_unique_and_semantic(drawings: tuple[Drawing, ...]) -> None:
    for d in drawings:
        ids = [i.id for v in d.views for i in v.items]
        assert len(ids) == len(set(ids)), d.id
        for i in ids:
            assert re.fullmatch(r"[a-z-]+:[A-Za-z0-9+:-]+", i), i
    d = next(d for d in drawings if d.id == "beam:B1+B2")
    assert labels(d)["label:supportB:top:1"] == "2Y20-B02"
    assert labels(d)["label:span1-left:link:1"] == "10Y10-B05-300"


def test_a_re_design_keeps_the_drawing_and_label_ids(building: Project) -> None:
    """More top bars over B on L1's B1+B2: the line leaves its group, its drawing keeps the id
    "beam:B1+B2" and the support label keeps "label:supportB:top:1" with the new bars."""
    code = get_code(building.settings.code, building.settings.code_settings())
    before = next(d for d in beam_drawings(building, code) if d.id == "beam:B1+B2")
    changed = cmd.set_property(building, ["B1"], "bars", {"top_end": "4Y20"}).project
    again = designed(changed)
    after = {d.id: d for d in beam_drawings(again, code)}
    assert after["beam:B1+B2"].title == "B1+B2 (L1)"
    assert after["beam:B5+B6"].title == "B5+B6 (typ. L1–L3)"  # the rest of the old group
    old, new = labels(before), labels(after["beam:B1+B2"])
    assert old["label:supportB:top:1"] != new["label:supportB:top:1"]
    assert new["label:supportB:top:1"].startswith("3Y20-")  # the longer 60 %, now of 4Y20
    assert set(old) <= set(new)  # every label of the old drawing keeps its id


def test_stale_and_provisional_flags(building: Project) -> None:
    beam = next(r for r in building.results if r.element_id == "B1")
    stale = building.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "out_of_date"}) if r is beam else r
                for r in building.results
            )
        }
    )
    code = get_code(building.settings.code, building.settings.code_settings())
    flags = {d.id: d.out_of_date for d in beam_drawings(stale, code)}
    assert flags["beam:B1+B2"] and not flags["beam:B3+B4"]
    # a slab without a design makes every mark provisional
    slab = next(r for r in building.results if r.element_id == "S1")
    undesigned = building.model_copy(
        update={"results": tuple(r for r in building.results if r is not slab)}
    )
    assert all(d.provisional_marks for d in beam_drawings(undesigned, code))


def test_scene_matches_the_snapshot(drawings: tuple[Drawing, ...]) -> None:
    d = next(d for d in drawings if d.id == "beam:B1+B2")
    actual = json.dumps(d.to_json(), indent=1, ensure_ascii=False) + "\n"
    path = SNAPSHOTS / "beam_B1+B2.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_SNAPSHOTS=1"
    assert actual == path.read_text(encoding="utf-8")


def test_text_width_comes_from_the_pdf_font() -> None:
    narrow, wide = Text("a", "1111", (0.0, 0.0)), Text("b", "WWWW", (0.0, 0.0))
    assert 0 < narrow.width_mm < wide.width_mm
    assert Text("c", "B03", (10.0, 0.0), anchor="middle").box()[0] < 10.0
