"""View scales through the API (spec 26 step 3, 6.5a): a view set to another offered scale is
laid out again; a move is stored with the scale it was made at and applies only at that scale
(it returns when the scale returns); one undo step; marks nothing out of date; only that
drawing is laid out again."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from api.test_drawing_edits import BEAM, built, command, items_of, session
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.catalog import DrawingCatalog
from engine.model.project import Project

LABEL = "label:span1:bottom:1"


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture
def api(tmp_path: Path, building: Project) -> Iterator[TestClient]:
    with TestClient(create_app(TOKEN)) as c:
        path = str(saved(tmp_path, building))
        assert c.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
        yield c


def beam(api: TestClient) -> dict[str, object]:
    from urllib.parse import quote

    out = api.get(f"/api/v1/results/drawings/{quote(BEAM, safe='')}", headers=HEADERS)
    assert out.status_code == 200, out.text
    data: dict[str, object] = out.json()
    return data


def view(drawing: dict[str, object], view_id: str) -> dict[str, object]:
    views = drawing["views"]
    assert isinstance(views, list)
    found: dict[str, object] = next(v for v in views if v["id"] == view_id)
    return found


def scale_to(api: TestClient, scale: int, status: int = 200, view_id: str = "elevation") -> None:
    command(api, {"type": "set_view_scale", "drawing_id": BEAM, "view_id": view_id,
                  "scale": scale}, status)  # fmt: skip


def test_offered_scales_and_the_default(api: TestClient) -> None:
    out = beam(api)
    elevation, section = view(out, "elevation"), view(out, "section:span1")
    assert (elevation["scale"], elevation["default_scale"]) == (50, 50)
    assert elevation["allowed_scales"] == [20, 25, 50, 100]
    assert section["allowed_scales"] == [10, 20, 25]


def test_moves_live_at_the_scale_they_were_made_at(api: TestClient) -> None:
    results = session(api).current().project.results
    at_50 = items_of(beam(api))[LABEL]["at"]
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": LABEL,
                  "dx_mm": 3.0, "dy_mm": 0.0})  # fmt: skip
    moved = items_of(beam(api))[LABEL]
    assert moved["moved"] and moved["at"] != at_50
    scale_to(api, 100)
    out = beam(api)
    assert view(out, "elevation")["scale"] == 100
    plain = items_of(out)[LABEL]
    assert not plain["moved"]  # the 1:50 move does not apply at 1:100
    assert session(api).current().history.undo_label == "Scale elevation of B1+B2 1:100"
    command(api, {"type": "move_drawing_label", "drawing_id": BEAM, "item_id": LABEL,
                  "dx_mm": -1.0, "dy_mm": 1.0})  # fmt: skip
    moves = beam(api)["label_moves"]
    assert isinstance(moves, list)
    stored = [(m["dx_mm"], m["scale"]) for m in moves]
    assert sorted(stored) == [(-1.0, 100), (3.0, 50)]
    scale_to(api, 50)  # back to the default: forgotten, the 1:50 move returns
    back = beam(api)
    assert items_of(back)[LABEL] == moved and view(back, "elevation")["scale"] == 50
    edit = next(e for e in session(api).current().project.drawing_edits if e.drawing_id == BEAM)
    assert edit.scales == ()
    assert session(api).current().project.results == results  # nothing out of date
    api.post("/api/v1/undo", headers=HEADERS)
    assert view(beam(api), "elevation")["scale"] == 100


def test_only_that_drawing_is_laid_out_again(api: TestClient) -> None:
    beam(api)
    catalog = built(api)
    assert isinstance(catalog, DrawingCatalog)
    before = set(catalog._drawings)
    scale_to(api, 25, view_id="section:span1")
    beam(api)
    assert built(api) is catalog  # a view scale is a drawing edit: no rebuild
    added = set(catalog._drawings) - before
    assert added == {(BEAM, (("section:span1", 25),))}


def test_refusals_change_nothing(api: TestClient) -> None:
    before = session(api).current().project
    scale_to(api, 30, 422)  # not offered
    scale_to(api, 10, 422)  # a section scale, not an elevation's
    scale_to(api, 50, 404, view_id="section:nowhere")
    assert session(api).current().project == before
