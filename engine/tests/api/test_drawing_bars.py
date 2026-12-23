"""Bar changes from drawing labels (spec 26 step 2, 6.4b-3) on the designed, gridded 4-storey
fixture: through the existing overrides, on every member of the group by default (every one goes
out of date) or on one member only, which splits the group after Re-run and passes the drawing
edits on; slab labels and other bars are read-only with the reason."""

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from api.test_drawing_edits import command, session
from detailing.test_column_runs import designed
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.bar_targets import BarTarget, NotEditableError, bar_target
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.edits import edited, effective_edit
from engine.drawings.scene import Text
from engine.model.elements import Beam, Column, Foundation
from engine.model.project import Project

BEAM = "beam:B1+B2"


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def catalog(building: Project) -> DrawingCatalog:
    return DrawingCatalog(building)


@pytest.fixture
def api(tmp_path: Path, building: Project) -> Iterator[TestClient]:
    with TestClient(create_app(TOKEN)) as c:
        path = str(saved(tmp_path, building))
        assert c.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
        yield c


def target(catalog: DrawingCatalog, project: Project, drawing: str, item: str) -> BarTarget:
    return bar_target(project, catalog.head(drawing), item)


def element(api: TestClient, element_id: str) -> object:
    return next(e for e in session(api).current().project.elements if e.id == element_id)


def stale(api: TestClient) -> set[str]:
    return {
        r.element_id for r in session(api).current().project.results if r.status == "out_of_date"
    }


def test_labels_map_to_their_overrides(catalog: DrawingCatalog, building: Project) -> None:
    head = catalog.head(BEAM)
    bottom = target(catalog, building, BEAM, "section:span1:label:span1:bottom:1")
    assert bottom.what == "Bottom bars, span 1" and bottom.form == "bars"
    assert [(p.element_id, p.key, p.member) for p in bottom.places] == [
        (line.split("+")[0], "bottom", line) for line in head.members
    ]  # the first beam of each line makes span 1
    top = target(catalog, building, BEAM, "label:supportB:top:1")
    assert {(p.element_id, p.key) for p in top.places if p.member == "B1+B2"} == {
        ("B1", "top_end"),
        ("B2", "top_start"),
    }
    column = target(catalog, building, "column:C1", "label:L2:main:1")
    assert (column.what, column.form) == ("Bars, L2", "bars")
    assert [(p.element_id, p.key) for p in column.places] == [
        (c, "L2") for c in catalog.head("column:C1").members
    ]
    link = target(catalog, building, "column:C1", "section:L1:label:L1:link:1")
    assert (link.form, link.places[0].field) == ("link", "link_mm")
    pad = target(catalog, building, "foundation:F1", "plan:label:0:bottom:y:2")
    assert (pad.what, pad.form, pad.places[0].key) == ("Bottom bars along y", "spaced", "y")
    assert bottom.current == top.current == column.current == pad.current == ""
    for drawing, item, why in [
        ("slab:L1", "label:S1:x_span:bottom:1", "slab bars are read-only"),
        (BEAM, "label:span1-left:link:1", "link legs in Properties"),
        (BEAM, "label:span1:through:1", "only bottom bars"),
        ("column:C1", "label:L1:starter:1", "starter bars follow"),
    ]:
        with pytest.raises(NotEditableError, match=why):
            target(catalog, building, drawing, item)


def test_the_bar_target_endpoint(api: TestClient) -> None:
    def get(drawing: str, item: str) -> dict[str, object]:
        url = f"/api/v1/results/drawings/{quote(drawing, safe='')}/bars"
        out = api.get(url, params={"item": item}, headers=HEADERS)
        assert out.status_code == 200, out.text
        data: dict[str, object] = out.json()
        return data

    beam = get(BEAM, "label:span1:bottom:1")
    assert beam["editable"] and beam["what"] == "Bottom bars, span 1" and beam["current"] == ""
    assert isinstance(beam["members"], list) and beam["members"][0] == "B1+B2"
    slab = get("slab:L1", "label:S1:x_span:bottom:1")
    assert not slab["editable"] and "read-only" in str(slab["reason"])
    missing = api.get("/api/v1/results/drawings/beam%3AB99/bars?item=x", headers=HEADERS)
    assert missing.status_code == 404


def test_a_group_change_sets_every_member_and_marks_them_out_of_date(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    lines = catalog.head(BEAM).members
    first_beams = [line.split("+")[0] for line in lines]
    command(api, {"type": "set_drawing_bars", "drawing_id": BEAM,
                  "item_id": "label:span1:bottom:1", "text": "3Y20"})  # fmt: skip
    for beam_id in first_beams:
        beam = element(api, beam_id)
        assert isinstance(beam, Beam) and beam.bars and beam.bars.bottom
        assert (beam.bars.bottom.count, beam.bars.bottom.diameter_mm) == (3, 20)
    assert set(first_beams) <= stale(api)
    history = session(api).current().history
    assert history.undo_label == f"Change bottom bars, span 1 on {len(lines)} members"
    # top bars at support B: both beams' ends, other places kept
    command(api, {"type": "set_drawing_bars", "drawing_id": BEAM,
                  "item_id": "label:supportB:top:1", "text": "3Y16 / 2Y12"})  # fmt: skip
    b1 = element(api, "B1")
    assert isinstance(b1, Beam) and b1.bars and b1.bars.top_end and b1.bars.bottom
    assert b1.bars.bottom.count == 3 and b1.bars.top_end.layer2 is not None
    out = api.get(
        f"/api/v1/results/drawings/{quote(BEAM, safe='')}/bars",
        params={"item": "label:supportB:top:1"},
        headers=HEADERS,
    ).json()
    assert out["current"] == "3Y16 / 2Y12 (2 layers)"
    # empty = back to the design's choice
    command(api, {"type": "set_drawing_bars", "drawing_id": BEAM,
                  "item_id": "label:span1:bottom:1", "text": ""})  # fmt: skip
    b1 = element(api, "B1")
    assert isinstance(b1, Beam) and b1.bars and b1.bars.bottom is None and b1.bars.top_end


def test_columns_and_pads(api: TestClient, catalog: DrawingCatalog) -> None:
    members = catalog.head("column:C1").members
    command(api, {"type": "set_drawing_bars", "drawing_id": "column:C1",
                  "item_id": "label:L2:main:1", "text": "8Y20"})  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": "column:C1",
                  "item_id": "label:L2:link:1", "text": "10"})  # fmt: skip
    for c in members:
        column = element(api, c)
        assert isinstance(column, Column)
        assert [(b.storey_id, b.count, b.diameter_mm) for b in column.bars] == [("L2", 8, 20)]
        assert [(x.storey_id, x.link_mm) for x in column.link_mm] == [("L2", 10)]
    command(api, {"type": "set_drawing_bars", "drawing_id": "foundation:F1",
                  "item_id": "plan:label:0:bottom:x:1", "text": "Y16 @ 200"})  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": "foundation:F1",
                  "item_id": "plan:label:0:bottom:y:1", "text": "Y12 @ 150"})  # fmt: skip
    pad = element(api, "F1")
    assert isinstance(pad, Foundation) and pad.bars and pad.bars.x and pad.bars.y
    assert (pad.bars.x.diameter_mm, pad.bars.x.spacing_mm) == (16, 200)  # x kept
    assert set(catalog.head("foundation:F1").members) <= stale(api)


def test_this_member_only_splits_the_group_and_passes_the_edits_on(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    lines = catalog.head(BEAM).members
    member = lines[1]
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM,
                  "item_id": "label:span1:bottom:1", "dx_mm": 2.0, "dy_mm": 0.0})  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": BEAM,
                  "item_id": "label:span1:bottom:1", "text": "3Y20", "member": member})  # fmt: skip
    project = session(api).current().project
    changed = {e.id for e in project.elements if isinstance(e, Beam) and e.bars}
    assert changed == {member.split("+")[0]}
    assert session(api).current().history.undo_label == f"Change bottom bars, span 1 on {member}"
    # after Re-run the member's line has bars of its own: a drawing of its own, which takes
    # the group's label move (the stored edit names the group's members)
    edit = next(e for e in project.drawing_edits if e.drawing_id == BEAM)
    assert member in edit.members
    head = DrawingCatalog(project).head(BEAM)
    split = type(head)(f"beam:{member}", "beam", member, (member,), False, False)
    inherited, source = effective_edit(project, split)
    assert source == BEAM and inherited is not None and inherited.labels == edit.labels
    unknown = {"type": "set_drawing_bars", "drawing_id": BEAM, "item_id": "label:span1:bottom:1"}
    command(api, {**unknown, "text": "3Y20", "member": "B99"}, 404)


def test_refusals_change_nothing(api: TestClient) -> None:
    before = session(api).current().project
    bars = {"type": "set_drawing_bars", "drawing_id": BEAM, "item_id": "label:span1:bottom:1"}
    command(api, {**bars, "text": "3Y14"}, 422)  # not a bar size
    command(api, {**bars, "text": "3T20"}, 422)  # wrong letter
    command(api, {**bars, "item_id": "label:span1:through:1", "text": "2Y20"}, 422)
    command(api, {"type": "set_drawing_bars", "drawing_id": "slab:L1",
                  "item_id": "label:S1:x_span:bottom:1", "text": "Y12 @ 200"}, 422)  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": "foundation:F1",
                  "item_id": "plan:label:0:bottom:x:1", "text": "Y16"}, 422)  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": "column:C1",
                  "item_id": "label:L2:link:1", "text": "ten"}, 422)  # fmt: skip
    assert session(api).current().project == before


def test_after_re_design_the_member_has_its_own_drawing_with_the_groups_moves(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    """End to end: this member only, then Design again: the group splits and the new drawing
    takes the group's label move."""
    member = catalog.head(BEAM).members[1]
    label = "label:span1:bottom:1"
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": label,
                  "dx_mm": 2.0, "dy_mm": 0.0})  # fmt: skip
    command(api, {"type": "set_drawing_bars", "drawing_id": BEAM, "item_id": label,
                  "text": "3Y25", "member": member})  # fmt: skip
    redesigned = DrawingCatalog(designed(session(api).current().project))
    heads = {h.id: h for h in redesigned.heads}
    assert member not in heads[BEAM].members  # the group split
    split = next(h for h in redesigned.heads if member in h.members)
    edit, source = effective_edit(session(api).current().project, split)
    assert source == BEAM and edit is not None
    out = edited(redesigned.drawing(split.id), edit, source)
    moved = next(i for v in out.views for i in v.items if i.id == label)
    base = next(i for v in redesigned.drawing(split.id).views for i in v.items if i.id == label)
    assert isinstance(moved, Text) and isinstance(base, Text) and moved.moved
    assert moved.at == (base.at[0] + 2.0, base.at[1])
    assert "Y25-" in moved.text  # the corner bars of the new 3Y25 (one more is curtailed)
    assert f"Label and dimension moves taken from {BEAM} (group split)" in out.warnings
