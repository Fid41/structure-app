"""POST /api/v1/commands (spec 10 step 1b): every command through the API, converted from
the project length unit, undoable and redoable exactly, saved and reopened."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.history import model_state
from engine.model.elements import Beam, Column, Wall
from engine.model.geometry import GridLineRef
from engine.model.project import Project

from .test_project import HEADERS, TOKEN, post

URL = "/api/v1"
GRID: dict[str, Any] = {
    "lines": [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "offset": 6000},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "offset": 4500},
    ]
}
SOIL = {"name": "Laterite", "bearing_capacity_kPa": 150, "unit_weight_kN_per_m3": 19}


def call(client: TestClient, method: str, route: str, body: Any = None, status: int = 200) -> Any:
    response = client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)
    assert response.status_code == status, response.text
    return response.json()


def command(client: TestClient, body: dict[str, Any], status: int = 200) -> Any:
    return call(client, "POST", "commands", body, status)


def project_of(response: Any) -> Project:
    return Project.model_validate(response["project"])


def element(project: Project, element_id: str) -> Any:
    return next(e for e in project.elements if e.id == element_id)


def open_with_grid(client: TestClient, path: Path, unit: str = "mm") -> None:
    body = {"path": str(path), "settings": {"length_unit": unit}}
    assert post(client, "create", body).status_code == 200
    grid = GRID
    if unit == "m":
        grid = {"lines": [{**line, "offset": line["offset"] / 1000} for line in GRID["lines"]]}
    call(client, "POST", "project/grids", grid)
    call(
        client,
        "POST",
        "project/storeys",
        {"name": "Ground", "height": 3500 if unit == "mm" else 3.5},
    )
    call(
        client, "POST", "project/storeys", {"name": "First", "height": 3000 if unit == "mm" else 3}
    )


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


def frame(client: TestClient) -> None:
    """C1, C2 on grid 1; B1 between them on S2; a soil and a pad under C1."""
    command(
        client,
        {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1", "storey_to": "S2"},
    )
    command(
        client,
        {"type": "add_column", "at": {"x": 6000, "y": 0}, "storey_from": "S1", "storey_to": "S2"},
    )
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S2",
            "start": {"node": "N1"},
            "end": {"x": 6000, "y": 0},
        },
    )
    command(client, {"type": "add_soil", **SOIL})
    command(
        client,
        {"type": "add_foundation", "foundation_type": "pad", "supports": ["C1"], "soil_ref": "SP1"},
    )


# --- each command ------------------------------------------------------------------------


def test_add_column_at_a_grid_intersection(client: TestClient) -> None:
    response = command(
        client, {"type": "add_column", "at": {"x": 6000, "y": 4500}, "storey_from": "S1"}
    )
    assert response["created"] == ["C1"]
    assert response["history"]["undo_label"] == "Add column C1"
    project = project_of(response)
    assert element(project, "C1") == Column(
        id="C1", node="N1", storey_from="S1", storey_to="S1", b_mm=230, h_mm=230
    )
    assert project.nodes[0].grid_lines == (
        GridLineRef(grid_id="G1", label="B"),
        GridLineRef(grid_id="G1", label="2"),
    )


def test_points_are_converted_from_metres(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    project = project_of(
        command(client, {"type": "add_column", "at": {"x": 6, "y": 4.5}, "storey_from": "S1"})
    )
    n1 = project.nodes[0]
    assert (n1.x_mm, n1.y_mm) == (6000, 4500)
    assert [r.label for r in n1.grid_lines] == ["B", "2"]


def test_frame_of_columns_beam_soil_and_foundation(client: TestClient) -> None:
    frame(client)
    project = project_of(call(client, "GET", "project/current"))
    assert [e.id for e in project.elements] == ["C1", "C2", "B1", "F1"]
    assert element(project, "B1") == Beam(
        id="B1", storey_id="S2", start_node="N1", end_node="N2", b_mm=230, h_mm=450
    )
    assert [n.id for n in project.nodes] == ["N1", "N2"]
    assert project.soils[0].id == "SP1"


def test_add_slab_and_wall(client: TestClient) -> None:
    frame(client)
    response = command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S1",
            "storey_to": "S2",
            "points": [{"x": 0, "y": 4500}, {"x": 6000, "y": 4500}],
            "is_core": True,
        },
    )
    assert response["created"] == ["W1"]
    project = project_of(response)
    assert element(project, "W1") == Wall(
        id="W1",
        storey_from="S1",
        storey_to="S2",
        polyline=("N3", "N4"),
        thickness_mm=200,
        is_core=True,
    )
    close_bay(client)
    slab = command(
        client,
        {
            "type": "add_slab",
            "storey_id": "S2",
            "boundary": ["B1", "B2", "W1", "B3"],
            "slab_type": "one_way",
        },
    )
    assert slab["created"] == ["S1"]
    assert element(project_of(slab), "S1").thickness_mm == 150


def close_bay(client: TestClient) -> None:
    """B2 and B3 on S2 close the bay B1 (y 0) / W1 (y 4500) (unit 3.7: slabs need a panel)."""
    for x in (0, 6000):
        command(
            client,
            {
                "type": "add_beam",
                "storey_id": "S2",
                "start": {"x": x, "y": 0},
                "end": {"x": x, "y": 4500},
            },
        )


def test_add_slab_undoes_and_redoes_exactly(client: TestClient) -> None:
    frame(client)
    command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S2",
            "points": [{"x": 0, "y": 4500}, {"x": 6000, "y": 4500}],
        },
    )
    close_bay(client)
    before = project_of(call(client, "GET", "project/current"))
    done = command(
        client, {"type": "add_slab", "storey_id": "S2", "boundary": ["B1", "B2", "W1", "B3"]}
    )
    after = project_of(done)
    assert done["history"]["undo_label"] == "Add slab S1"
    assert model_state(project_of(call(client, "POST", "undo"))) == model_state(before)
    assert model_state(project_of(call(client, "POST", "redo"))) == model_state(after)


def test_move_column_and_multi_select_edit(client: TestClient) -> None:
    frame(client)
    moved = command(client, {"type": "move_column", "id": "C2", "to": {"x": 6000, "y": 4500}})
    project = project_of(moved)
    assert element(project, "C2").node == "N3"
    assert {n.id for n in project.nodes} == {"N1", "N2", "N3"}  # N2 still holds B1's end
    edited = command(
        client, {"type": "set_property", "ids": ["C1", "C2"], "field": "b_mm", "value": 300}
    )
    assert edited["history"]["undo_label"] == "Edit 2 elements: b_mm"
    assert [element(project_of(edited), i).b_mm for i in ("C1", "C2")] == [300, 300]


def test_soil_edit_and_delete(client: TestClient) -> None:
    command(client, {"type": "add_soil", **SOIL})
    edited = command(client, {"type": "edit_soil", "id": "SP1", **SOIL, "founding_depth_mm": 1200})
    assert project_of(edited).soils[0].founding_depth_mm == 1200
    deleted = command(client, {"type": "delete_soil", "id": "SP1"})
    assert project_of(deleted).soils == ()


# --- delete with preview -----------------------------------------------------------------


def test_dry_run_delete_lists_dependents_and_changes_nothing(client: TestClient) -> None:
    frame(client)
    before = call(client, "GET", "project/current")
    preview = command(client, {"type": "delete_elements", "ids": ["C1"], "dry_run": True})
    assert preview["preview"] == {
        "elements": ["C1"],
        "dependents": ["F1"],
        "loads": [],
        "warnings": [],
    }
    assert preview["project"] == before["project"]
    assert preview["history"] == before["history"]  # not recorded


def test_delete_removes_dependents_in_one_undoable_command(client: TestClient) -> None:
    frame(client)
    before = project_of(call(client, "GET", "project/current"))
    deleted = command(client, {"type": "delete_elements", "ids": ["C1"]})
    assert deleted["preview"] is None
    assert deleted["history"]["undo_label"] == "Delete C1 (+1 dependent)"
    after = project_of(deleted)
    assert [e.id for e in after.elements] == ["C2", "B1"]
    assert [n.id for n in after.nodes] == ["N1", "N2"]  # N1 still holds B1's start
    undone = project_of(call(client, "POST", "undo"))
    assert model_state(undone) == model_state(before)  # column and pad both back
    redone = project_of(call(client, "POST", "redo"))
    assert model_state(redone) == model_state(after)


# --- undo / redo of every command --------------------------------------------------------


COMMANDS: list[tuple[str, dict[str, Any], str]] = [
    (
        "add column",
        {"type": "add_column", "at": {"x": 0, "y": 4500}, "storey_from": "S1"},
        "Add column C3",
    ),
    (
        "add beam",
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"node": "N1"},
            "end": {"x": 0, "y": 4500},
        },
        "Add beam B2",
    ),
    (
        "add wall",
        {
            "type": "add_wall",
            "storey_from": "S1",
            "points": [{"x": 0, "y": 4500}, {"x": 6000, "y": 4500}],
        },
        "Add wall W1",
    ),
    (
        "add foundation",
        {"type": "add_foundation", "foundation_type": "pad", "supports": ["C2"], "soil_ref": "SP1"},
        "Add foundation F2",
    ),
    (
        "move column",
        {"type": "move_column", "id": "C1", "to": {"x": 0, "y": 4500}},
        "Move column C1",
    ),
    (
        "set property",
        {"type": "set_property", "ids": ["B1"], "field": "h_mm", "value": 600},
        "Edit B1: h_mm",
    ),
    ("delete", {"type": "delete_elements", "ids": ["B1"]}, "Delete B1"),
    ("add soil", {"type": "add_soil", **SOIL}, "Add soil SP2"),
    ("edit soil", {"type": "edit_soil", "id": "SP1", **SOIL, "name": "Clay"}, "Edit soil SP1"),
]


@pytest.mark.parametrize(("name", "body", "label"), COMMANDS, ids=[c[0] for c in COMMANDS])
def test_every_command_undoes_and_redoes_exactly(
    client: TestClient, name: str, body: dict[str, Any], label: str
) -> None:
    frame(client)
    before = project_of(call(client, "GET", "project/current"))
    done = command(client, body)
    after = project_of(done)
    assert done["history"]["undo_label"] == label
    assert model_state(after) != model_state(before)
    assert model_state(project_of(call(client, "POST", "undo"))) == model_state(before)
    assert model_state(project_of(call(client, "POST", "redo"))) == model_state(after)


def test_delete_soil_undoes(client: TestClient) -> None:
    command(client, {"type": "add_soil", **SOIL})
    command(client, {"type": "delete_soil", "id": "SP1"})
    assert [s.id for s in project_of(call(client, "POST", "undo")).soils] == ["SP1"]


def test_commands_save_and_reopen(client: TestClient, tmp_path: Path) -> None:
    frame(client)
    expected = project_of(call(client, "GET", "project/current"))
    assert post(client, "close").json() == {"closed": True}
    reopened = project_of(post(client, "open", {"path": str(tmp_path / "job.mtsd")}).json())
    assert model_state(reopened) == model_state(expected)


def test_grid_edit_drops_refs_but_keeps_nodes(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 6000, "y": 4500}, "storey_from": "S1"})
    lines = [line for line in GRID["lines"] if line["label"] != "B"]
    edited = project_of(call(client, "PUT", "project/grids/G1", {"lines": lines}))
    n1 = edited.nodes[0]
    assert (n1.x_mm, n1.y_mm) == (6000, 4500)
    assert n1.grid_lines == (GridLineRef(grid_id="G1", label="2"),)


# --- errors ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"type": "move_column", "id": "C9", "to": {"node": "N1"}}, "no element C9"),
        (
            {"type": "add_beam", "storey_id": "S1", "start": {"node": "N9"}, "end": {"node": "N1"}},
            "no node N9",
        ),
        ({"type": "edit_soil", "id": "SP9", **SOIL}, "no soil SP9"),
        ({"type": "delete_elements", "ids": ["X1"], "dry_run": True}, "no element X1"),
    ],
)
def test_unknown_ids_are_404(client: TestClient, body: dict[str, Any], message: str) -> None:
    frame(client)
    assert command(client, body, status=404)["detail"] == message


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S9"},
            "C3: unknown storey S9",
        ),
        (
            {"type": "set_property", "ids": ["C1"], "field": "id", "value": "X"},
            "C1: id cannot be edited",
        ),
        (
            {"type": "set_property", "ids": ["C1"], "field": "b_mm", "value": -1},
            "C1: b_mm: Input should be greater than 0",
        ),
        (
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x": 0, "y": 0},
                "end": {"x": 0.5, "y": 0},
            },
            "a beam needs two different points",
        ),
        ({"type": "delete_soil", "id": "SP1"}, "soil SP1 is used by F1; change them first"),
        (
            {
                "type": "add_foundation",
                "foundation_type": "pad",
                "supports": ["B1"],
                "soil_ref": "SP1",
            },
            "F2: unknown column or wall B1",
        ),
    ],
)
def test_broken_rules_are_422_and_change_nothing(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    frame(client)
    before = call(client, "GET", "project/current")
    detail = command(client, body, status=422)["detail"]
    assert message in detail
    assert call(client, "GET", "project/current") == before


@pytest.mark.parametrize(
    "body",
    [
        {"type": "explode"},
        {"type": "add_column", "at": {"x": 0}, "storey_from": "S1"},
        {"type": "add_column", "at": {"x": 0, "y": 0, "node": "N1"}, "storey_from": "S1"},
        {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1", "colour": "red"},
        {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1", "b_mm": 0},
        {"type": "add_wall", "storey_from": "S1", "points": [{"x": 0, "y": 0}]},
        {"type": "set_property", "ids": [], "field": "b_mm", "value": 1},
    ],
)
def test_invalid_requests_are_422(client: TestClient, body: dict[str, Any]) -> None:
    command(client, body, status=422)


def test_without_a_project_is_409() -> None:
    client = TestClient(create_app(TOKEN))
    body = {"type": "add_soil", **SOIL}
    response = client.post(f"{URL}/commands", json=body, headers=HEADERS)
    assert response.status_code == 409


def test_token_required(client: TestClient) -> None:
    assert client.post(f"{URL}/commands", json={"type": "add_soil", **SOIL}).status_code == 401


def test_route_is_in_the_openapi_schema(client: TestClient) -> None:
    schema = client.get("/openapi.json", headers=HEADERS).json()
    assert "/api/v1/commands" in schema["paths"]
    assert "CommandResponse" in schema["components"]["schemas"]


def test_world_mm_points_are_not_converted(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    body = {"type": "add_column", "at": {"x_mm": 6000, "y_mm": 4500}, "storey_from": "S1"}
    n1 = project_of(command(client, body)).nodes[0]
    assert (n1.x_mm, n1.y_mm) == (6000, 4500)
    assert [r.label for r in n1.grid_lines] == ["B", "2"]
