"""Member drawing endpoints (spec 26 step 2, unit 6.4a) on the designed 4-storey fixture: the
list is the catalog's heads, one drawing is the engine's scene in paper mm with every dimension's
line, ticks and text placed by the engine, the list follows a model edit, and errors."""

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.scene import Dimension, Leader, Text
from engine.model.project import Project

URL = "/api/v1/results/drawings"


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


def url(drawing_id: str) -> str:
    return f"{URL}/{quote(drawing_id, safe='')}"


def test_the_list_is_the_catalog(api: TestClient, catalog: DrawingCatalog) -> None:
    out = api.get(URL, headers=HEADERS).json()
    assert out["code_label"] == "BS 8110 Amd 3"
    assert [
        (d["id"], d["kind"], d["title"], tuple(d["members"]), d["out_of_date"])
        for d in out["drawings"]
    ] == [(h.id, h.kind, h.title, h.members, h.out_of_date) for h in catalog.heads]
    assert out["drawings"][0]["id"] == "beam:B1+B2"


def test_one_drawing_is_the_engine_scene(api: TestClient, catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    out = api.get(url("beam:B1+B2"), headers=HEADERS).json()
    assert out["title_lines"] == list(drawing.title_lines)
    assert out["notes"] == list(drawing.notes) and out["warnings"] == list(drawing.warnings)
    assert [v["id"] for v in out["views"]] == [v.id for v in drawing.views]
    view = drawing.views[0]
    items = {i["id"]: i for i in out["views"][0]["items"]}
    assert len(items) == len(view.items)
    for item in view.items:
        got = items[item.id]
        assert got["type"] == item.type
        if isinstance(item, Text):
            assert (got["text"], got["anchor"]) == (item.text, item.anchor)
            assert got["at"] == pytest.approx(list(item.at), abs=0.006)
        if isinstance(item, Dimension):  # placed by the engine; the viewer only scales
            assert got["text"] == item.text
            assert got["text_at"] == pytest.approx(list(item.text_centre()), abs=0.006)
            assert got["text_angle_deg"] == pytest.approx(item.text_angle_deg(), abs=0.006)
            a, b = item.line()
            assert got["line"] == [
                pytest.approx(list(a), abs=0.006),
                pytest.approx(list(b), abs=0.006),
            ]
            assert len(got["ticks"]) == 2
        if isinstance(item, Leader):
            assert got["points"][-1] == pytest.approx(list(item.points[-1]), abs=0.006)


def test_slab_plan_bar_key_and_every_drawing_opens(
    api: TestClient, catalog: DrawingCatalog
) -> None:
    for head in catalog.heads:
        out = api.get(url(head.id), headers=HEADERS)
        assert out.status_code == 200, head.id
        drawing = catalog.drawing(head.id)
        assert [[k["label"], k["full"]] for k in out.json()["bar_key"]] == [
            list(pair) for pair in drawing.bar_key
        ]


def test_the_list_follows_a_model_edit(api: TestClient) -> None:
    before = {d["id"]: d for d in api.get(URL, headers=HEADERS).json()["drawings"]}
    assert before["beam:B1+B2"]["out_of_date"] is False
    edit = {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 500}
    assert api.post("/api/v1/commands", json=edit, headers=HEADERS).is_success
    after = {d["id"]: d for d in api.get(URL, headers=HEADERS).json()["drawings"]}
    assert after["beam:B1+B2"]["out_of_date"] is True


def test_unknown_drawing_no_project_and_no_token(api: TestClient, tmp_path: Path) -> None:
    assert api.get(url("beam:B99"), headers=HEADERS).status_code == 404
    with TestClient(create_app(TOKEN)) as c:
        assert c.get(URL, headers=HEADERS).status_code == 409
        assert c.get(url("beam:B1+B2"), headers=HEADERS).status_code == 409
        assert c.get(URL).status_code == 401
    paths = create_app(TOKEN).openapi()["paths"]
    assert "/api/v1/results/drawings" in paths
    assert "/api/v1/results/drawings/{drawing_id}" in paths
