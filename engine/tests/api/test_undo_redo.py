"""POST /api/v1/undo and /api/v1/redo (spec 10 step 1a): every model edit endpoint is
recorded under its label and undoes / redoes exactly; view-only edits are not recorded."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.history import model_state
from engine.model.project import Project

from .test_project import HEADERS, TOKEN, post

URL = "/api/v1"
GRID = {
    "lines": [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "offset": 6000},
        {"label": "1", "axis": "y", "offset": 0},
    ]
}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    assert post(client, "create", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    return client


def call(client: TestClient, method: str, route: str, body: Any = None, status: int = 200) -> Any:
    response = client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)
    assert response.status_code == status, response.text
    return response.json()


def project_of(response: Any) -> Project:
    return Project.model_validate(response["project"])


def seed(client: TestClient) -> None:
    """A grid and two storeys to edit."""
    call(client, "POST", "project/grids", GRID)
    call(client, "POST", "project/storeys", {"name": "Ground", "height": 3500})
    call(client, "POST", "project/storeys", {"name": "First", "height": 3000})


def settings_body(client: TestClient) -> dict[str, Any]:
    current = call(client, "GET", "project/current")
    settings: dict[str, Any] = current["project"]["settings"]
    return {"settings": {**settings, "name": "Renamed"}}


EDITS: list[tuple[str, str, str, Any, str]] = [
    ("add grid", "POST", "project/grids", GRID, "Add grid G2"),
    ("edit grid", "PUT", "project/grids/G1", {"lines": GRID["lines"][:2]}, "Edit grid G1"),
    (
        "add lines",
        "POST",
        "project/grids/G1/lines",
        {"axis": "y", "text": "2 × 4500"},
        "Add lines to grid G1",
    ),
    ("delete grid", "DELETE", "project/grids/G1", None, "Delete grid G1"),
    ("add storey", "POST", "project/storeys", {"name": "Roof", "height": 3000}, "Add storey S3"),
    (
        "edit storey",
        "PUT",
        "project/storeys/S1",
        {"name": "Ground", "height": 4000},
        "Edit storey S1",
    ),
    ("delete storey", "DELETE", "project/storeys/S2", None, "Delete storey S2"),
    ("reorder", "POST", "project/storeys/order", {"ids": ["S2", "S1"]}, "Reorder storeys"),
    ("base level", "POST", "project/storeys/base-level", {"base_level_m": -1.2}, "Set base level"),
]


@pytest.mark.parametrize(
    ("name", "method", "route", "body", "label"), EDITS, ids=[e[0] for e in EDITS]
)
def test_every_model_edit_undoes_and_redoes_exactly(
    client: TestClient, name: str, method: str, route: str, body: Any, label: str
) -> None:
    seed(client)
    before = project_of(call(client, "GET", "project/current"))
    edited = call(client, method, route, body)
    after = project_of(edited)
    assert model_state(after) != model_state(before)
    assert edited["history"]["undo_label"] == label

    undone = call(client, "POST", "undo")
    assert model_state(project_of(undone)) == model_state(before)
    assert undone["history"]["redo_label"] == label
    assert undone["history"]["can_redo"] is True
    assert "view" in undone  # the editor's model view comes back with it

    redone = call(client, "POST", "redo")
    assert model_state(project_of(redone)) == model_state(after)
    assert redone["history"]["undo_label"] == label
    assert redone["history"]["can_redo"] is False


def test_settings_change_undoes(client: TestClient) -> None:
    before = project_of(call(client, "GET", "project/current"))
    changed = call(client, "POST", "project/settings", settings_body(client))
    assert changed["history"]["undo_label"] == "Change settings"
    undone = call(client, "POST", "undo")
    assert project_of(undone).settings == before.settings


def test_edits_undo_in_reverse_order(client: TestClient) -> None:
    seed(client)  # Add grid G1, Add storey S1, Add storey S2
    labels = []
    for _ in range(3):
        labels.append(call(client, "POST", "undo")["history"]["redo_label"])
    assert labels == ["Add storey S2", "Add storey S1", "Add grid G1"]
    empty = project_of(call(client, "GET", "project/current"))
    assert empty.grids == () and empty.storeys == ()
    call(client, "POST", "undo", status=409)


def test_a_new_edit_clears_redo(client: TestClient) -> None:
    seed(client)
    call(client, "POST", "undo")
    response = call(client, "POST", "project/storeys", {"name": "Other", "height": 3000})
    assert response["history"]["can_redo"] is False
    call(client, "POST", "redo", status=409)


def test_view_only_edits_are_not_recorded(client: TestClient) -> None:
    call(client, "POST", "project/grids", GRID)
    hidden = call(client, "POST", "project/grids/G1/visibility", {"visible": False})
    assert hidden["history"]["undo_label"] == "Add grid G1"
    tree = call(client, "POST", "project/view/tree", {"expanded": []})
    assert tree["history"]["undo_label"] == "Add grid G1"


def test_undo_keeps_the_view(client: TestClient) -> None:
    call(client, "POST", "project/grids", GRID)
    call(client, "POST", "project/storeys", {"name": "Ground", "height": 3500})
    call(client, "POST", "project/grids/G1/visibility", {"visible": False})
    undone = call(client, "POST", "undo")  # undoes the storey, not the hidden grid
    assert project_of(undone).view.hidden_grid_ids == ("G1",)
    assert project_of(undone).storeys == ()


def test_unchanged_edit_is_not_recorded(client: TestClient) -> None:
    call(client, "POST", "project/grids", GRID)
    again = call(client, "PUT", "project/grids/G1", GRID)  # same grid
    assert again["history"]["undo_label"] == "Add grid G1"
    call(client, "POST", "undo")
    call(client, "POST", "undo", status=409)


def test_refused_edit_is_not_recorded(client: TestClient) -> None:
    call(client, "POST", "project/storeys", {"name": "Ground", "height": 3500})
    call(client, "POST", "project/storeys", {"name": "Ground", "height": 3000}, status=422)
    response = call(client, "GET", "project/current")
    assert response["history"]["undo_label"] == "Add storey S1"


def test_undone_state_saves_and_reopens(client: TestClient, tmp_path: Path) -> None:
    seed(client)
    call(client, "POST", "undo")
    expected = project_of(call(client, "GET", "project/current"))
    assert post(client, "close").json() == {"closed": True}
    reopened = post(client, "open", {"path": str(tmp_path / "job.mtsd")}).json()
    assert model_state(project_of(reopened)) == model_state(expected)
    revision = reopened["history"]["model_revision"]
    assert reopened["history"] == {
        "can_undo": False,
        "can_redo": False,
        "undo_label": None,
        "redo_label": None,
        "model_revision": revision,
    }


def test_new_project_has_an_empty_history(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    created = post(client, "create", {"path": str(tmp_path / "new.mtsd")}).json()
    assert created["history"]["can_undo"] is False
    call(client, "POST", "undo", status=409)
    call(client, "POST", "redo", status=409)


@pytest.mark.parametrize("route", ["undo", "redo"])
def test_without_a_project_is_409(route: str) -> None:
    client = TestClient(create_app(TOKEN))
    response = client.post(f"{URL}/{route}", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["detail"] == "no project is open"


@pytest.mark.parametrize("route", ["undo", "redo"])
def test_nothing_to_do_is_409_with_the_message(client: TestClient, route: str) -> None:
    response = client.post(f"{URL}/{route}", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["detail"] == f"nothing to {route}"


@pytest.mark.parametrize("route", ["undo", "redo"])
def test_token_required(client: TestClient, route: str) -> None:
    assert client.post(f"{URL}/{route}").status_code == 401


def test_routes_are_in_the_openapi_schema(client: TestClient) -> None:
    schema = client.get("/openapi.json", headers=HEADERS).json()
    assert {"/api/v1/undo", "/api/v1/redo"} <= set(schema["paths"])
    assert "ModelView" in schema["components"]["schemas"]
    assert "GridsStoreysView" not in schema["components"]["schemas"]


def test_model_revision_follows_model_edits_not_view_changes(client: TestClient) -> None:
    """Spec 12 step 2: the UI marks its validation report out of date when this changes."""
    start = call(client, "GET", "project/current")["history"]["model_revision"]
    grid = {"lines": [{"label": "A", "axis": "x", "offset": 0}]}
    added = call(client, "POST", "project/grids", grid)
    assert added["history"]["model_revision"] == start + 1
    hidden = call(client, "POST", "project/grids/G1/visibility", {"visible": False})
    assert hidden["history"]["model_revision"] == start + 1  # view only
    assert call(client, "POST", "undo")["history"]["model_revision"] == start + 2
    assert call(client, "POST", "redo")["history"]["model_revision"] == start + 3
