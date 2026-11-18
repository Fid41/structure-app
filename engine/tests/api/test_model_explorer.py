"""Model explorer in the view and its saved expanded state (unit 3.5d)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.model.project import Project

from .test_project import HEADERS, TOKEN, full_file, post

URL = "/api/v1/project"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


@pytest.fixture
def sample(client: TestClient, tmp_path: Path) -> Path:
    path, _ = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    return path


def call(client: TestClient, method: str, route: str, body: Any = None, status: int = 200) -> Any:
    response = client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)
    assert response.status_code == status, response.text
    return response.json()


def expand(client: TestClient, keys: list[str], status: int = 200) -> Any:
    return call(client, "POST", "view/tree", {"expanded": keys}, status)


def state(client: TestClient) -> str:
    return str(client.get(f"{URL}/status", headers=HEADERS).json()["state"])


def keys_of(node: dict[str, Any]) -> list[str]:
    return [node["key"], *(k for child in node["children"] for k in keys_of(child))]


@pytest.mark.usefixtures("sample")
def test_view_carries_the_tree_and_the_default_expanded_state(client: TestClient) -> None:
    view = call(client, "GET", "grids-storeys")["view"]
    tree = view["tree"]
    assert (tree["key"], tree["label"], tree["kind"], tree["icon"]) == (
        "project",
        "Four-storey office, Lekki — Block A",
        "folder",
        "project",
    )
    assert [(c["label"], c["count"]) for c in tree["children"]] == [
        ("Grids", 2),
        ("Storeys", 2),
        ("Foundations", 3),
    ]
    line = next(
        n
        for n in tree["children"][0]["children"][0]["children"][0]["children"]
        if n["label"] == "B"
    )
    assert line == {
        "key": "grid:G1/x/B",
        "kind": "grid_line",
        "icon": "grid_line",
        "label": "B",
        "detail": "6000",
        "count": None,
        "select_key": "gridline:G1:B",
        "storey_id": None,
        "visible": None,
        "children": [],
    }
    assert view["tree_expanded"] == ["project", "grids", "storeys"]
    assert len(keys_of(tree)) == len(set(keys_of(tree)))


@pytest.mark.usefixtures("sample")
def test_expanded_state_is_saved_with_the_project(client: TestClient, sample: Path) -> None:
    keys = ["project", "storeys", "storey:GF", "storey:GF/columns"]
    response = expand(client, keys)
    assert response["view"]["tree_expanded"] == keys
    assert Project.model_validate(response["project"]).view.tree_expanded == tuple(keys)
    post(client, "save")
    post(client, "close")
    post(client, "open", {"path": str(sample)})
    assert call(client, "GET", "grids-storeys")["view"]["tree_expanded"] == keys


@pytest.mark.usefixtures("sample")
def test_unknown_and_repeated_keys_are_dropped(client: TestClient) -> None:
    response = expand(client, ["grids", "grid:G9", "grids", "storey:GF", "nonsense"])
    assert response["view"]["tree_expanded"] == ["grids", "storey:GF"]


@pytest.mark.usefixtures("sample")
def test_collapse_all_saves_an_empty_set(client: TestClient) -> None:
    assert expand(client, [])["view"]["tree_expanded"] == []


@pytest.mark.usefixtures("sample")
def test_expanding_marks_nothing_out_of_date(client: TestClient) -> None:
    before = Project.model_validate(call(client, "GET", "grids-storeys")["project"])
    after = Project.model_validate(expand(client, ["grid:G1", "grid:G1/x"])["project"])
    assert after.results == before.results
    assert after.settings == before.settings


@pytest.mark.usefixtures("sample")
def test_unchanged_state_is_not_an_edit(client: TestClient) -> None:
    post(client, "save")
    expand(client, ["project", "grids", "storeys"])  # the default, never saved
    assert state(client) == "saved"
    expand(client, ["grids"])
    assert state(client) in {"pending", "saving"}
    post(client, "save")
    expand(client, ["grids", "nonsense"])  # same after dropping the unknown key
    assert state(client) == "saved"


@pytest.mark.usefixtures("sample")
def test_deleted_grid_keys_leave_the_expanded_state(client: TestClient) -> None:
    expand(client, ["grids", "grid:G2", "grid:G2/x"])
    view = call(client, "DELETE", "grids/G2")["view"]
    assert view["tree_expanded"] == ["grids"]


@pytest.mark.usefixtures("sample")
def test_bad_bodies_are_422(client: TestClient) -> None:
    call(client, "POST", "view/tree", {"expanded": "grids"}, 422)
    call(client, "POST", "view/tree", {"expanded": [], "extra": 1}, 422)
    call(client, "POST", "view/tree", {}, 422)


def test_without_a_project_is_409(client: TestClient) -> None:
    expand(client, [], status=409)


def test_needs_the_token(client: TestClient) -> None:
    assert client.post(f"{URL}/view/tree", json={"expanded": []}).status_code == 401
