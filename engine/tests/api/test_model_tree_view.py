"""Model tree data in the grids/storeys view (unit 3.5c): grid visibility as a saved view
setting, per-grid extent and tree text, element counts per storey, foundations project-wide.
"""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.project_store import open_project, save_project
from engine.model.elements import Beam, Column, Foundation, Wall
from engine.model.project import Project, ViewSettings
from engine.model.tree_counts import StoreyCounts, foundation_count, storey_element_counts
from model.sample import full_project

from .test_project import HEADERS, TOKEN, full_file, post

URL = "/api/v1/project"

ORTHOGONAL = {
    "lines": [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "offset": 6000},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "offset": 4500},
    ]
}
SKEWED = {
    "grid_type": "skewed",
    "angle_deg": 30,
    "origin_x": 20000,
    "lines": [
        {"label": "P", "axis": "x", "offset": 0},
        {"label": "Q", "axis": "x", "offset": 5000},
    ],
}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


@pytest.fixture
def two_grids(client: TestClient, tmp_path: Path) -> Path:
    path = tmp_path / "job.mtsd"
    assert post(client, "create", {"path": str(path)}).status_code == 200
    call(client, "POST", "grids", ORTHOGONAL)
    call(client, "POST", "grids", SKEWED)
    return path


def call(client: TestClient, method: str, route: str, body: Any = None, status: int = 200) -> Any:
    response = client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)
    assert response.status_code == status, response.text
    return response.json()


def hide(client: TestClient, grid_id: str, visible: bool = False, status: int = 200) -> Any:
    return call(client, "POST", f"grids/{grid_id}/visibility", {"visible": visible}, status)


# --- grids in the tree --------------------------------------------------------------


@pytest.mark.usefixtures("two_grids")
def test_tree_text_extent_and_visible(client: TestClient) -> None:
    grids = call(client, "GET", "grids-storeys")["view"]["grids"]
    assert [(g["tree_text"], g["visible"]) for g in grids] == [
        ("G1 · orthogonal", True),
        ("G2 · skewed 30.000°", True),
    ]
    # G1: x lines span y -1500..6000, y lines span x -1500..7500 (1500 mm overhang)
    assert grids[0]["extent"] == {
        "min_x_mm": -1500,
        "min_y_mm": -1500,
        "max_x_mm": 7500,
        "max_y_mm": 6000,
    }


def test_grid_without_lines_has_no_extent(client: TestClient, tmp_path: Path) -> None:
    assert post(client, "create", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    grid = call(client, "POST", "grids", {"lines": []})["view"]["grids"][0]
    assert grid["extent"] is None


@pytest.mark.usefixtures("two_grids")
def test_hiding_a_grid_drops_it_from_the_plan_extent(client: TestClient) -> None:
    both = call(client, "GET", "grids-storeys")["view"]
    g1 = both["grids"][0]["extent"]
    view = hide(client, "G2")["view"]
    assert [g["visible"] for g in view["grids"]] == [True, False]
    assert view["grids"][1]["extent"] is not None  # still known, for zoom to grid
    assert view["plan_extent"] == g1
    assert hide(client, "G1")["view"]["plan_extent"] is None
    shown = hide(client, "G2", visible=True)["view"]
    assert shown["plan_extent"] == shown["grids"][1]["extent"]
    assert hide(client, "G1", visible=True)["view"]["plan_extent"] == both["plan_extent"]


@pytest.mark.usefixtures("two_grids")
def test_visibility_is_saved_with_the_project(client: TestClient, two_grids: Path) -> None:
    project = Project.model_validate(hide(client, "G2")["project"])
    assert project.view == ViewSettings(hidden_grid_ids=("G2",))
    post(client, "save")
    post(client, "close")
    reopened = post(client, "open", {"path": str(two_grids)}).json()
    assert Project.model_validate(reopened["project"]).view.hidden_grid_ids == ("G2",)
    view = call(client, "GET", "grids-storeys")["view"]
    assert [g["visible"] for g in view["grids"]] == [True, False]


@pytest.mark.usefixtures("two_grids")
def test_visibility_marks_nothing_out_of_date(client: TestClient, tmp_path: Path) -> None:
    post(client, "close")
    other = tmp_path / "other"
    other.mkdir()
    path, _ = full_file(other)  # results: B1 fail, C1 out_of_date
    before = Project.model_validate(post(client, "open", {"path": str(path)}).json()["project"])
    after = Project.model_validate(hide(client, "G1")["project"])
    assert after.results == before.results
    assert after.settings == before.settings


@pytest.mark.usefixtures("two_grids")
def test_hiding_is_an_edit_and_an_unchanged_toggle_is_not(client: TestClient) -> None:
    post(client, "save")
    hide(client, "G1", visible=True)  # already visible
    assert client.get(f"{URL}/status", headers=HEADERS).json()["state"] == "saved"
    hide(client, "G1")
    assert client.get(f"{URL}/status", headers=HEADERS).json()["state"] in {"pending", "saving"}
    post(client, "save")
    hide(client, "G1")  # already hidden
    assert client.get(f"{URL}/status", headers=HEADERS).json()["state"] == "saved"


@pytest.mark.usefixtures("two_grids")
def test_deleting_a_hidden_grid_forgets_it(client: TestClient) -> None:
    hide(client, "G2")
    response = call(client, "DELETE", "grids/G2")
    assert Project.model_validate(response["project"]).view.hidden_grid_ids == ()
    # A new grid reusing the id G2 starts visible.
    assert call(client, "POST", "grids", SKEWED)["view"]["grids"][1]["visible"] is True


@pytest.mark.usefixtures("two_grids")
def test_unknown_grid_is_404_and_bad_body_422(client: TestClient) -> None:
    hide(client, "G9", status=404)
    call(client, "POST", "grids/G1/visibility", {"visible": "maybe"}, 422)
    call(client, "POST", "grids/G1/visibility", {"visible": True, "extra": 1}, 422)


def test_visibility_without_a_project_is_409(client: TestClient) -> None:
    hide(client, "G1", status=409)


def test_visibility_needs_the_token(client: TestClient) -> None:
    response = client.post(f"{URL}/grids/G1/visibility", json={"visible": False})
    assert response.status_code == 401


# --- view settings in the model and the file --------------------------------------


def test_hidden_grids_must_exist_and_be_unique() -> None:
    project = full_project()
    data = project.model_dump()
    data["view"] = {"hidden_grid_ids": ["G9"]}
    with pytest.raises(ValueError, match="view settings: unknown grid G9"):
        Project.model_validate(data)
    data["view"] = {"hidden_grid_ids": ["G1", "G1"]}
    with pytest.raises(ValueError, match="hidden grid"):
        Project.model_validate(data)


def test_file_without_a_view_row_opens_with_nothing_hidden(tmp_path: Path) -> None:
    path, saved = full_file(tmp_path)
    assert saved.view.hidden_grid_ids == ("G2",)
    with sqlite3.connect(path) as conn:
        conn.execute("DELETE FROM settings WHERE key = 'view'")
    conn.close()
    assert open_project(path).view == ViewSettings()


def test_view_row_round_trips(tmp_path: Path) -> None:
    path, saved = full_file(tmp_path)
    changed = saved.model_copy(update={"view": ViewSettings(hidden_grid_ids=("G1", "G2"))})
    assert save_project(path, changed).view.hidden_grid_ids == ("G1", "G2")
    assert open_project(path).view.hidden_grid_ids == ("G1", "G2")


# --- element counts -----------------------------------------------------------------


def test_element_counts_of_the_sample_project() -> None:
    # Sample: GF, L1. C1 GF→L1, C2 GF only; W1 GF→L1; B1, B2, S1, S2 on L1; F1-F3.
    counts = storey_element_counts(full_project())
    assert counts == {
        "GF": StoreyCounts(columns=2, beams=0, slabs=0, walls=1),
        "L1": StoreyCounts(columns=1, beams=2, slabs=2, walls=1),
    }
    assert foundation_count(full_project()) == 3


def test_columns_and_walls_count_on_every_storey_they_span_either_way() -> None:
    project = full_project()
    reversed_column = Column(
        id="C9", node="N3", storey_from="L1", storey_to="GF", b_mm=300, h_mm=300
    )
    wall = next(e for e in project.elements if isinstance(e, Wall))
    elements = (
        *[e for e in project.elements if not isinstance(e, Column | Beam | Foundation)],
        reversed_column,
    )
    assert wall in elements
    counts = storey_element_counts(project.model_copy(update={"elements": elements}))
    assert counts["GF"].columns == 1
    assert counts["L1"].columns == 1
    assert foundation_count(project.model_copy(update={"elements": elements})) == 0


def test_view_sends_counts_and_foundations(client: TestClient, tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    view = call(client, "GET", "grids-storeys")["view"]
    assert [(s["id"], s["element_counts"]) for s in view["storeys"]] == [
        ("GF", {"columns": 2, "beams": 0, "slabs": 0, "walls": 1}),
        ("L1", {"columns": 1, "beams": 2, "slabs": 2, "walls": 1}),
    ]
    assert view["foundation_count"] == 3
    assert [g["visible"] for g in view["grids"]] == [True, False]


def test_empty_project_counts_zero(client: TestClient, tmp_path: Path) -> None:
    post(client, "create", {"path": str(tmp_path / "job.mtsd")})
    call(client, "POST", "storeys", {"name": "Ground", "height": 3500})
    view = call(client, "GET", "grids-storeys")["view"]
    assert view["storeys"][0]["element_counts"] == {
        "columns": 0,
        "beams": 0,
        "slabs": 0,
        "walls": 0,
    }
    assert view["foundation_count"] == 0
