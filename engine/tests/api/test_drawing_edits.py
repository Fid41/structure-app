"""Drawing edits and the title block (spec 26 step 2, 6.4b-1) on the designed, gridded 4-storey
fixture: the engineer's moves, notes and title fields are applied on top of the cached drawing,
are undoable, save with the project, mark nothing out of date and never rebuild the catalog;
every model, settings and design change still rebuilds it."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from api.test_drawings_api import _change_settings, url
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.edits import edited, effective_edit, is_label, leader_of
from engine.drawings.scene import Dimension, DrawingHead, Leader, Text
from engine.io.session import ProjectSession
from engine.model.drawing_edits import DrawingEdit, LabelMove
from engine.model.project import Project

COMMANDS = "/api/v1/commands"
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


def session(api: TestClient) -> ProjectSession:
    s: ProjectSession = api.app.state.project_session  # type: ignore[attr-defined]
    return s


def built(api: TestClient) -> DrawingCatalog | None:
    opened = session(api).current()
    return session(api).drawings.peek(str(opened.path), opened.project)


def command(api: TestClient, body: dict[str, object], status: int = 200) -> dict[str, object]:
    out = api.post(COMMANDS, json=body, headers=HEADERS)
    assert out.status_code == status, out.text
    data: dict[str, object] = out.json()
    return data


def label_and_dimension(catalog: DrawingCatalog) -> tuple[Text, Dimension]:
    items = [i for v in catalog.drawing(BEAM).views for i in v.items]
    label = next(i for i in items if is_label(i))
    dimension = next(i for i in items if isinstance(i, Dimension))
    assert isinstance(label, Text)
    return label, dimension


def r(*values: float) -> list[float]:
    return [round(v, 2) for v in values]


def items_of(out: dict[str, object]) -> dict[str, dict[str, object]]:
    views = out["views"]
    assert isinstance(views, list)
    return {i["id"]: i for v in views for i in v["items"]}


def test_a_label_move_is_applied_on_top_and_keeps_its_leader_on_the_bar(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    label, dimension = label_and_dimension(catalog)
    leader = next(
        i for v in catalog.drawing(BEAM).views for i in v.items if i.id == leader_of(label.id)
    )
    assert isinstance(leader, Leader)
    before = api.get(url(BEAM), headers=HEADERS).json()
    one = built(api)
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": label.id,
                  "dx_mm": 4.0, "dy_mm": -2.5})  # fmt: skip
    command(api, {"type": "move_drawing_dimension", "drawing_id": BEAM, "item_id": dimension.id,
                  "offset_mm": 3.0, "along_mm": -6.0})  # fmt: skip
    out = api.get(url(BEAM), headers=HEADERS).json()
    assert built(api) is one  # no rebuild
    moved, line = items_of(out)[label.id], items_of(out)[dimension.id]
    assert moved["moved"] and moved["at"] == r(label.at[0] + 4.0, label.at[1] - 2.5)
    tail = items_of(out)[leader.id]["points"]
    assert isinstance(tail, list)
    assert tail[-1] == r(*leader.points[-1])  # still on the bar
    assert tail[0] == r(leader.points[0][0] + 4.0, leader.points[0][1] - 2.5)
    shifted = Dimension(**{**dimension.__dict__, "offset_mm": dimension.offset_mm + 3.0,
                           "along_mm": -6.0})  # fmt: skip
    assert line["moved"] and line["text_at"] == r(*shifted.text_centre())
    assert line["text"] == dimension.text  # the value is never edited
    assert out["label_moves"] == [{"item_id": label.id, "dx_mm": 4.0, "dy_mm": -2.5, "scale": 50}]
    # a second move replaces the first (stored as the total offset)
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": label.id,
                  "dx_mm": 1.0, "dy_mm": 1.0})  # fmt: skip
    again = api.get(url(BEAM), headers=HEADERS).json()
    assert items_of(again)[label.id]["at"] == r(label.at[0] + 1.0, label.at[1] + 1.0)
    # reset puts it back; Ctrl+Z steps back through the moves
    command(api, {"type": "reset_drawing_item", "drawing_id": BEAM, "item_id": label.id})
    reset = api.get(url(BEAM), headers=HEADERS).json()
    assert items_of(reset)[label.id] == items_of(before)[label.id]
    history = api.post("/api/v1/undo", headers=HEADERS).json()["history"]
    assert history["redo_label"] == "Reset item on B1+B2"
    assert items_of(api.get(url(BEAM), headers=HEADERS).json())[label.id]["moved"]
    assert built(api) is one


def test_edits_mark_nothing_out_of_date_and_save_with_the_project(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    label, _ = label_and_dimension(catalog)
    results = session(api).current().project.results
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": label.id,
                  "dx_mm": 2.0, "dy_mm": 0.0})  # fmt: skip
    note = command(api, {"type": "add_drawing_note", "drawing_id": BEAM, "text": "Laps as BS 8666"})
    assert note["created"] == ["N1"]
    command(api, {"type": "set_drawing_title", "drawing_id": BEAM, "number": "S-201",
                  "revision": "P1"})  # fmt: skip
    command(api, {"type": "set_title_block", "company": "Metta Tech", "drawn_by": "O. Ade"})
    assert session(api).current().project.results == results
    out = api.get(url(BEAM), headers=HEADERS).json()
    assert out["engineer_notes"] == [{"id": "N1", "text": "Laps as BS 8666"}]
    title = out["title_block"]
    assert (title["number"], title["revision"], title["edited"]) == (
        "S-201",
        "P1",
        ["number", "revision"],
    )
    assert title["title"] == catalog.head(BEAM).title  # generated, not edited
    assert (title["company"], title["drawn_by"], title["checked_by"]) == (
        "Metta Tech",
        "O. Ade",
        "",
    )
    path = str(session(api).current().path)
    assert api.post("/api/v1/project/close", headers=HEADERS).is_success
    assert api.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
    reopened = api.get(url(BEAM), headers=HEADERS).json()
    assert reopened["engineer_notes"] == out["engineer_notes"]
    assert reopened["title_block"] == title and reopened["label_moves"] == out["label_moves"]
    # the generated value comes back with null; notes edit and delete
    command(api, {"type": "set_drawing_title", "drawing_id": BEAM, "number": None})
    command(api, {"type": "edit_drawing_note", "drawing_id": BEAM, "note_id": "N1", "text": "X"})
    command(api, {"type": "delete_drawing_note", "drawing_id": BEAM, "note_id": "N1"})
    final = api.get(url(BEAM), headers=HEADERS).json()
    # back to the generated number: S-B-01 for the first beam drawing (6.5c, founder)
    assert final["title_block"]["number"] == "S-B-01" and final["engineer_notes"] == []


def test_refusals_change_nothing(api: TestClient, catalog: DrawingCatalog) -> None:
    label, dimension = label_and_dimension(catalog)
    before = session(api).current().project
    move = {"type": "move_drawing_label", "drawing_id": BEAM, "dx_mm": 1.0, "dy_mm": 1.0}
    command(api, {**move, "item_id": dimension.id}, 404)  # not a label
    command(api, {**move, "item_id": "label:nowhere"}, 404)
    command(api, {**move, "item_id": label.id, "drawing_id": "beam:B99"}, 404)
    command(api, {"type": "move_drawing_dimension", "drawing_id": BEAM, "item_id": label.id}, 404)
    command(api, {"type": "reset_drawing_item", "drawing_id": BEAM, "item_id": label.id}, 404)
    command(api, {"type": "add_drawing_note", "drawing_id": BEAM, "text": "  "}, 422)
    command(
        api, {"type": "edit_drawing_note", "drawing_id": BEAM, "note_id": "N9", "text": "x"}, 404
    )
    command(api, {**move, "item_id": label.id, "dx_mm": "inf"}, 422)
    assert session(api).current().project == before


@pytest.mark.parametrize(
    "change",
    [
        {"column_detailing.kicker_mm": 100},  # outside the design, still a drawing input
        {"covers.beam_mm": 35},
        {"bs8110.fcu_MPa": 35},
        {"beam_detailing.link_diameter_mm": 8},
    ],
)
def test_every_settings_change_rebuilds_but_edits_do_not(
    api: TestClient, catalog: DrawingCatalog, change: dict[str, object]
) -> None:
    label, _ = label_and_dimension(catalog)
    api.get(url(BEAM), headers=HEADERS)
    one = built(api)
    assert one is not None
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": label.id,
                  "dx_mm": 2.0, "dy_mm": 2.0})  # fmt: skip
    command(api, {"type": "set_title_block", "checked_by": "B. Eze"})
    api.get(url(BEAM), headers=HEADERS)
    assert built(api) is one
    _change_settings(api, change)
    assert built(api) is None  # this state has no catalog yet
    api.get(url(BEAM), headers=HEADERS)
    assert built(api) is not one


def test_a_design_run_and_a_model_edit_rebuild(api: TestClient) -> None:
    api.get(url(BEAM), headers=HEADERS)
    one = built(api)
    project = session(api).current().project
    first = project.results[0]
    session(api).apply_results((first.model_copy(update={"data": {**first.data, "x": 1}}),), {})
    assert built(api) is None
    api.get(url(BEAM), headers=HEADERS)
    two = built(api)
    assert two is not one and two is not None
    beam = next(e for e in project.elements if e.id == "B1")
    command(api, {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500})
    assert built(api) is None
    del beam


def test_moved_items_that_clash_are_flagged_and_missing_ones_reported(
    catalog: DrawingCatalog, building: Project
) -> None:
    label, _ = label_and_dimension(catalog)
    other = next(
        i for v in catalog.drawing(BEAM).views for i in v.items
        if is_label(i) and i.id != label.id and isinstance(i, Text)
    )  # fmt: skip
    dx, dy = other.at[0] - label.at[0], other.at[1] - label.at[1]  # onto another label
    edit = DrawingEdit(
        drawing_id=BEAM,
        labels=(
            LabelMove(item_id=label.id, dx_mm=dx, dy_mm=dy),
            LabelMove(item_id="label:gone", dx_mm=1.0, dy_mm=1.0),
        ),
    )
    out = edited(catalog.drawing(BEAM), edit, None)
    moved = next(i for v in out.views for i in v.items if i.id == label.id)
    assert isinstance(moved, Text) and moved.moved and moved.clash
    assert f"{label.text}: moved where it clashes (highlighted)" in out.warnings
    assert "A moved item (label:gone) is no longer on this drawing" in out.warnings
    assert edited(catalog.drawing(BEAM), None, None) is catalog.drawing(BEAM)


def test_a_group_split_off_an_edited_group_takes_its_moves(
    catalog: DrawingCatalog, building: Project
) -> None:
    label, _ = label_and_dimension(catalog)
    old = DrawingEdit(
        drawing_id="beam:B1+B2",
        members=("B1+B2", "B5+B6"),
        labels=(LabelMove(item_id=label.id, dx_mm=3.0, dy_mm=0.0),),
    )
    project = building.model_copy(update={"drawing_edits": (old,)})
    split = DrawingHead("beam:B5+B6", "beam", "B5+B6 (L1)", ("B5+B6",), False, False)
    edit, source = effective_edit(project, split)
    assert source == "beam:B1+B2" and edit is not None
    assert edit.drawing_id == "beam:B5+B6" and edit.labels == old.labels and edit.notes == ()
    out = edited(catalog.drawing(BEAM), edit, source)
    assert "Label and dimension moves taken from beam:B1+B2 (group split)" in out.warnings
    unrelated = DrawingHead("beam:B9+B10", "beam", "B9+B10", ("B9+B10",), False, False)
    assert effective_edit(project, unrelated) == (None, None)


def test_a_schema_3_file_opens_with_drawing_edits_by_drawing(tmp_path: Path) -> None:
    from engine.io.migrations import LATEST_SCHEMA_VERSION, schema_version

    building = gridded_building()
    path = saved(tmp_path, building)
    conn = sqlite3.connect(path, isolation_level=None)
    try:  # as a schema 3 file looks: element-keyed drawing edits, no title block row
        conn.execute("DROP TABLE drawing_edits")
        conn.execute(
            "CREATE TABLE drawing_edits (element_id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
            " data TEXT NOT NULL)"
        )
        conn.execute("DELETE FROM settings WHERE key = 'title_block'")
        conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")
    finally:
        conn.close()
    with TestClient(create_app(TOKEN)) as api:
        assert api.post(
            "/api/v1/project/open", json={"path": str(path)}, headers=HEADERS
        ).is_success
        project = session(api).current().project
        assert project.drawing_edits == () and project.title_block.company == ""
        command(api, {"type": "set_title_block", "company": "Metta Tech"})
        assert api.post("/api/v1/project/close", headers=HEADERS).is_success
    conn = sqlite3.connect(path)
    try:
        assert schema_version(conn) == LATEST_SCHEMA_VERSION == 4
    finally:
        conn.close()
