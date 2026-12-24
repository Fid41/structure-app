"""Beam drawings (spec 26 step 1, units 6.3a-1 and 6.3a-2) of the designed 4-storey fixture on pads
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
from engine.drawings.scene import (
    Circle,
    Dimension,
    Drawing,
    Polyline,
    Text,
    clashes,
    text_width_mm,
    wrap,
)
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
    assert titles["beam:B1+B2"] == "B1+B2, B5+B6, B13+B14, B17+B18, B25+B26, B29+B30 (L1–L3)"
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


def test_nothing_overlaps_in_any_view(drawings: tuple[Drawing, ...]) -> None:
    """No label, support name, cut letter or dimension figure overlaps another text or is
    crossed by a bar, link, outline, leader or dimension line (founder: crowding near
    support B), apart from its own leader or line."""
    for d in drawings:
        for view in d.views:
            assert clashes(view) == [], (d.id, view.id)


def test_support_names_sit_in_their_stubs(drawings: tuple[Drawing, ...]) -> None:
    d = next(d for d in drawings if d.id == "beam:B1+B2")
    items = {i.id: i for i in d.view("elevation").items}
    name, stub = items["support-name:B"], items["support:B"]
    assert isinstance(name, Text) and name.text == "C4" and isinstance(stub, Polyline)
    xs, ys = [p[0] for p in stub.points], [p[1] for p in stub.points]
    x0, y0, x1, y1 = name.box()
    assert min(xs) < x0 < x1 < max(xs) and min(ys) < y0 < y1 < -450 / 50  # below the beam


def test_support_stubs_end_in_break_lines(drawings: tuple[Drawing, ...]) -> None:
    """Both stub ends are drawn cut short: a zig-zag at the top and the bottom (founder)."""
    d = next(d for d in drawings if d.id == "beam:B1+B2")
    stub = d.view("elevation").items
    for item in stub:
        if not item.id.startswith("support:"):
            continue
        assert isinstance(item, Polyline) and item.closed and len(item.points) == 12
        ys = sorted({round(p[1], 6) for p in item.points})
        top, bottom = max(ys), min(ys)
        # the zigs: points above the top end and below the bottom end of the straight sides
        assert sum(1 for p in item.points if p[1] > top - 2.5) == 6
        assert sum(1 for p in item.points if p[1] < bottom + 2.5) == 6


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
    assert (
        after["beam:B5+B6"].title == "B5+B6, B13+B14, B17+B18, B25+B26, B29+B30 (L1–L3)"
    )  # the rest of the old group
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


def circles(d: Drawing, view: str) -> list[Circle]:
    return [i for i in d.view(view).items if isinstance(i, Circle)]


def test_sections_at_mid_span_and_supports_with_cut_letters(drawings: tuple[Drawing, ...]) -> None:
    d = next(d for d in drawings if d.id == "beam:B1+B2")
    assert [(v.id, v.title, v.scale) for v in d.views] == [
        ("elevation", "Elevation", 50),
        ("section:span1", "A–A", 20),
        ("section:supportB", "B–B", 20),
        ("section:span2", "C–C", 20),
    ]
    cuts = {t.id: t.text for t in d.view("elevation").texts() if t.id.startswith("cut:")}
    assert cuts["cut:span1:top"] == cuts["cut:span1:bottom"] == "A"
    assert cuts["cut:supportB:top"] == "B"
    # support B, inside the lap of the bottom bars: 3Y20 top (2 long + 1 short, as
    # scheduled) and both spans' 2Y20 continuing bottom pairs, each with its own label
    labels_b = {
        t.id.removeprefix("section:supportB:"): t.text for t in d.view("section:supportB").texts()
    }
    assert labels_b == {
        "label:supportB:top:1": "2Y20-B02",
        "label:supportB:top:2": "1Y20-B03",
        "label:span1:bottom:1": "2Y20-B01",
        "label:span2:bottom:1": "2Y20-B01",
    }
    bottom = [c for c in circles(d, "section:supportB") if c.centre[1] < -10.0]
    assert len(circles(d, "section:supportB")) == 7 and len(bottom) == 4
    assert len({round(c.centre[1], 6) for c in bottom}) == 1  # side by side in one layer
    assert len(circles(d, "section:span1")) == 4  # 2Y20 bottom + 2Y20 through bars


def test_two_layers_at_a_support_by_hand(drawings: tuple[Drawing, ...]) -> None:
    """B3+B4 support B, 2Y25 / 2Y20 (2 layers), 230 wide, cover 30, links 10, gap 25, 1:20:
    layer 1 at 30 + 10 + 25/2 = 52.5 mm (-2.625 paper), corners at ±(75 - 12.5) = ±62.5 mm
    (±3.125); layer 2 at 52.5 + 12.5 + 25 + 10 = 100 mm (-5.0), bars in line at
    ±(75 - 10) = ±65 mm (±3.25)."""
    d = next(d for d in drawings if d.id == "beam:B3+B4")
    top = sorted(
        ((round(c.centre[0], 3), round(c.centre[1], 3), round(c.radius_mm * 40))
         for c in circles(d, "section:supportB") if c.centre[1] > -10.0),
    )  # fmt: skip
    assert top == [(-3.25, -5.0, 20), (-3.125, -2.625, 25), (3.125, -2.625, 25), (3.25, -5.0, 20)]


def test_titles_list_every_line_and_wrap(drawings: tuple[Drawing, ...]) -> None:
    d = next(d for d in drawings if d.id == "beam:B7+B8")
    assert d.title == "B7+B8, B11+B12, B19+B20, B23+B24, B31+B32, B35+B36, B43+B44, B47+B48 (L1–L4)"
    assert d.title_lines == (d.title,)  # 143 mm at 3.5 mm: within the 150 mm title width
    assert wrap(d.title, 3.5, 80.0) == (
        "B7+B8, B11+B12, B19+B20, B23+B24, B31+B32,",
        "B35+B36, B43+B44, B47+B48 (L1–L4)",
    )
    for line in wrap(d.title, 3.5, 80.0):
        assert text_width_mm(line, 3.5) <= 80.0
