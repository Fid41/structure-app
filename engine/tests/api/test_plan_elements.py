"""Spec 10 step 2a through the API: element outlines in the model view, rotate 90° and undo,
nodes following a grid edit undone in one step, node collisions refused."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from engine.api import create_app
from engine.io.history import model_state
from engine.model.settings import DefaultSizes

from .test_commands import GRID, call, command, open_with_grid, project_of
from .test_project import TOKEN


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


def view(response: Any) -> Any:
    return response["view"]


def test_view_has_column_and_beam_outlines(client: TestClient) -> None:
    command(
        client,
        {
            "type": "add_column",
            "at": {"x": 6000, "y": 0},
            "storey_from": "S1",
            "storey_to": "S2",
            "b_mm": 300,
            "h_mm": 500,
        },
    )
    response = command(
        client,
        {"type": "add_beam", "storey_id": "S2", "start": {"x": 0, "y": 0}, "end": {"node": "N1"}},
    )
    column = view(response)["columns"][0]
    assert column["id"] == column["label"] == "C1"
    assert column["storey_ids"] == ["S1", "S2"]
    assert column["status"] == "not_designed"
    assert column["centre"] == {"x_mm": 6000, "y_mm": 0}
    assert column["outline"] == [
        {"x_mm": 5850, "y_mm": -250},
        {"x_mm": 6150, "y_mm": -250},
        {"x_mm": 6150, "y_mm": 250},
        {"x_mm": 5850, "y_mm": 250},
    ]
    beam = view(response)["beams"][0]
    assert (beam["storey_id"], beam["start_node"], beam["end_node"]) == ("S2", "N2", "N1")
    assert beam["outline"] == [
        {"x_mm": 0, "y_mm": -115},
        {"x_mm": 6000, "y_mm": -115},
        {"x_mm": 6000, "y_mm": 115},
        {"x_mm": 0, "y_mm": 115},
    ]
    assert beam["label_point"] == {"x_mm": 3000, "y_mm": 0}
    assert beam["text_angle_deg"] == 0


def test_column_on_a_skewed_grid_is_drawn_turned(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "s.mtsd")
    skewed = {"grid_type": "skewed", "angle_deg": 30, "origin_x": 20000, "lines": GRID["lines"]}
    call(client, "POST", "project/grids", skewed)
    response = command(
        client,
        {
            "type": "add_column",
            "at": {"x": 20000, "y": 0},
            "storey_from": "S1",
            "b_mm": 300,
            "h_mm": 500,
        },
    )
    column = view(response)["columns"][0]
    assert column["angle_deg"] == 30
    # corner (-150, -250) turned 30° about (20000, 0): (-4.904, -291.506) + centre
    assert column["outline"][0] == {"x_mm": 19995.096, "y_mm": -291.506}


def test_rotate_then_undo(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    turned = command(client, {"type": "rotate_columns", "ids": ["C1"]})
    assert turned["history"]["undo_label"] == "Rotate C1 90°"
    assert view(turned)["columns"][0]["angle_deg"] == 90
    undone = call(client, "POST", "undo")
    assert view(undone)["columns"][0]["angle_deg"] == 0


def test_grid_edit_moves_elements_and_one_undo_restores_both(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 6000, "y": 4500}, "storey_from": "S1"})
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"x": 0, "y": 4500},
            "end": {"node": "N1"},
        },
    )
    before = project_of(call(client, "GET", "project/current"))
    lines = [{**line, "offset": 7500} if line["label"] == "B" else line for line in GRID["lines"]]
    moved = call(client, "PUT", "project/grids/G1", {"lines": lines})
    assert moved["history"]["undo_label"] == "Edit grid G1"
    assert view(moved)["columns"][0]["centre"] == {"x_mm": 7500, "y_mm": 4500}
    assert view(moved)["beams"][0]["end"] == {"x_mm": 7500, "y_mm": 4500}
    undone = project_of(call(client, "POST", "undo"))
    assert model_state(undone) == model_state(before)


def test_grid_edit_that_makes_nodes_meet_is_refused(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    command(client, {"type": "add_column", "at": {"x": 6000, "y": 0}, "storey_from": "S1"})
    before = call(client, "GET", "project/current")
    lines = [{**line, "offset": 0.5} if line["label"] == "B" else line for line in GRID["lines"]]
    response = call(client, "PUT", "project/grids/G1", {"lines": lines}, status=422)
    assert response["detail"] == "nodes N1 and N2 are 0.5 mm apart (must be more than 1 mm)"
    assert call(client, "GET", "project/current") == before


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"},
            "C2 duplicates C1: same node N1 on overlapping storeys",
        ),
        (
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x": 3000, "y": 0},
                "end": {"x": 9000, "y": 0},
            },
            "B2 overlaps B1 on storey S1 (collinear beams sharing a length)",
        ),
    ],
)
def test_duplicates_are_422_naming_the_existing_element(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"node": "N1"},
            "end": {"x": 6000, "y": 0},
        },
    )
    before = call(client, "GET", "project/current")
    assert command(client, body, status=422)["detail"] == message
    assert call(client, "GET", "project/current") == before


def test_label_and_size_text_follow_property_edits(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    added = command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"node": "N1"},
            "end": {"x": 6000, "y": 0},
        },
    )
    column, beam = view(added)["columns"][0], view(added)["beams"][0]
    assert (column["label_text"], column["size_text"]) == ("C1", "230×230")
    assert (beam["label_text"], beam["size_text"]) == ("B1", "230×450")
    edited = command(
        client, {"type": "set_property", "ids": ["C1", "B1"], "field": "h_mm", "value": 600}
    )
    assert [c["size_text"] for c in view(edited)["columns"]] == ["230×600"]
    assert [b["size_text"] for b in view(edited)["beams"]] == ["230×600"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1", "b_mm": 230.5},
            "b_mm: 230.5 mm: use whole millimetres",
        ),
        (
            {
                "type": "set_property",
                "ids": ["B1"],
                "field": "flange",
                "value": {"bf_mm": 900, "hf_mm": 150.2},
            },
            "B1: flange.hf_mm: 150.2 mm: use whole millimetres",
        ),
        (
            {"type": "add_slab", "storey_id": "S1", "boundary": ["B1"], "thickness_mm": 175.5},
            "thickness_mm: 175.5 mm: use whole millimetres",
        ),
    ],
)
def test_section_sizes_must_be_whole_millimetres(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"node": "N1"},
            "end": {"x": 6000, "y": 0},
        },
    )
    assert message in command(client, body, status=422)["detail"]


def test_default_sizes_must_be_whole_millimetres() -> None:
    with pytest.raises(ValidationError, match=r"230\.5 mm: use whole millimetres"):
        DefaultSizes(column_b_mm=230.5)
