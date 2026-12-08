"""Spec 10 step 3a through the API: slabs placed by a point inside a panel, panels / slabs /
walls in the model view, undo / redo, save and reopen, grid edits moving the slab, a split
panel kept as an issue, and 422 messages."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app

from .test_commands import GRID, call, command, open_with_grid, project_of
from .test_project import TOKEN, post


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


def bay(client: TestClient, storey: str = "S1") -> None:
    """Beams round grid bay A-B / 1-2 (6000 × 4500)."""
    ring = [(0, 0), (6000, 0), (6000, 4500), (0, 4500)]
    for i, (x, y) in enumerate(ring):
        x2, y2 = ring[(i + 1) % 4]
        command(
            client,
            {
                "type": "add_beam",
                "storey_id": storey,
                "start": {"x_mm": x, "y_mm": y},
                "end": {"x_mm": x2, "y_mm": y2},
            },
        )


def add_slab_at(client: TestClient, x: float, y: float, status: int = 200, **extra: Any) -> Any:
    body = {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": x, "y_mm": y}, **extra}
    return command(client, body, status)


def test_view_lists_the_panel_before_a_slab(client: TestClient) -> None:
    bay(client)
    response = call(client, "GET", "project/grids-storeys")
    (panel,) = response["view"]["panels"]
    assert panel == {
        "key": "S1:1",
        "storey_id": "S1",
        "polygon": [
            {"x_mm": 0, "y_mm": 0},
            {"x_mm": 6000, "y_mm": 0},
            {"x_mm": 6000, "y_mm": 4500},
            {"x_mm": 0, "y_mm": 4500},
        ],
        "members": ["B1", "B2", "B3", "B4"],
        "shape": "rectangular",
        "suggested_type": "two_way",
        "type_text": "two-way",
        "lx_text": "4500",
        "ly_text": "6000",
        "note": None,
        "slab_id": None,
        "label_point": {"x_mm": 3000, "y_mm": 2250},
    }
    assert response["view"]["slabs"] == []


def test_slab_by_a_point_in_the_view(client: TestClient) -> None:
    bay(client)
    response = add_slab_at(client, 1000, 1000)
    assert response["created"] == ["S1"]
    assert response["history"]["undo_label"] == "Add slab S1"
    (slab,) = response["view"]["slabs"]
    edges = slab.pop("edges")
    assert [e["condition"] for e in edges] == ["discontinuous"] * 4
    assert [e["reason"] for e in edges] == ["no slab across"] * 4
    assert slab.pop("panel_case_text") == "Case 9 — four edges discontinuous"
    assert slab == {
        "id": "S1",
        "label_text": "S1",
        "size_text": "150",
        "type_text": "two-way",
        "note_text": None,
        "is_cantilever": False,
        "storey_id": "S1",
        "boundary": ["B1", "B2", "B3", "B4"],
        "slab_type": "two_way",
        "thickness_mm": 150,
        "polygon": response["view"]["panels"][0]["polygon"],
        "label_point": {"x_mm": 3000, "y_mm": 2250},
        "issue": None,
        "status": "not_designed",
    }
    assert response["view"]["panels"][0]["slab_id"] == "S1"


def test_slab_point_in_metres(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    bay(client)
    body = {"type": "add_slab", "storey_id": "S1", "at": {"x": 1, "y": 1}}
    response = command(client, body)
    assert response["view"]["panels"][0]["lx_text"] == "4.500"
    assert response["view"]["slabs"][0]["boundary"] == ["B1", "B2", "B3", "B4"]


@pytest.mark.parametrize(
    ("x", "extra", "message"),
    [
        (
            -500,
            {},
            "no closed panel here: click inside beams or walls that close a loop on storey S1",
        ),
        (
            1000,
            {"slab_type": "irregular"},
            "S1: the panel is rectangular; choose one-way or two-way",
        ),
        (1000, {"thickness_mm": 175.5}, "thickness_mm: 175.5 mm: use whole millimetres"),
    ],
)
def test_refused_slabs_change_nothing(
    client: TestClient, x: float, extra: dict[str, Any], message: str
) -> None:
    bay(client)
    before = call(client, "GET", "project/current")
    assert add_slab_at(client, x, 1000, status=422, **extra)["detail"] == message
    assert call(client, "GET", "project/current") == before


def test_second_slab_in_a_panel_is_refused(client: TestClient) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    assert add_slab_at(client, 5000, 4000, status=422)["detail"] == (
        "this panel already has slab S1"
    )


@pytest.mark.parametrize(
    "body",
    [
        {"type": "add_slab", "storey_id": "S1"},
        {"type": "add_slab", "storey_id": "S1", "boundary": ["B1"], "at": {"x": 1, "y": 1}},
    ],
)
def test_slab_needs_a_point_or_a_boundary(client: TestClient, body: dict[str, Any]) -> None:
    assert "not both" in str(command(client, body, status=422)["detail"])


def test_slab_undo_redo_save_and_reopen(client: TestClient, tmp_path: Path) -> None:
    bay(client)
    placed = add_slab_at(client, 1000, 1000)
    undone = call(client, "POST", "undo")
    assert undone["view"]["slabs"] == []
    assert undone["history"]["redo_label"] == "Add slab S1"
    redone = call(client, "POST", "redo")
    assert redone["view"]["slabs"] == placed["view"]["slabs"]
    call(client, "POST", "project/save")
    assert call(client, "POST", "project/close") == {"closed": True}
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    reopened = call(client, "GET", "project/grids-storeys")
    assert reopened["view"]["slabs"] == placed["view"]["slabs"]


def test_grid_edit_moves_the_slab_and_one_undo_restores(client: TestClient) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    lines = [{**line, "offset": 7500} if line["label"] == "B" else line for line in GRID["lines"]]
    moved = call(client, "PUT", "project/grids/G1", {"lines": lines})
    (slab,) = moved["view"]["slabs"]
    assert {(p["x_mm"], p["y_mm"]) for p in slab["polygon"]} == {
        (0, 0),
        (7500, 0),
        (7500, 4500),
        (0, 4500),
    }
    assert moved["view"]["panels"][0]["ly_text"] == "7500"
    restored = call(client, "POST", "undo")
    assert restored["view"]["slabs"][0]["polygon"][1] == {"x_mm": 6000, "y_mm": 0}


def test_split_panel_keeps_the_slab_with_an_issue(client: TestClient) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    split = command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"x_mm": 3000, "y_mm": 0},
            "end": {"x_mm": 3000, "y_mm": 4500},
        },
    )
    (slab,) = split["view"]["slabs"]
    assert slab["polygon"] is None and slab["label_point"] is None
    assert slab["issue"] == "S1: its beams and walls no longer close exactly one panel"
    assert [p["slab_id"] for p in split["view"]["panels"]] == [None, None]
    assert [p["lx_text"] for p in split["view"]["panels"]] == ["3000", "3000"]


def test_irregular_panel_in_the_view(client: TestClient) -> None:
    ring = [(0, 0), (6000, 0), (6000, 3000), (3000, 3000), (3000, 6000), (0, 6000)]
    for i, (x, y) in enumerate(ring):
        x2, y2 = ring[(i + 1) % len(ring)]
        command(
            client,
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x_mm": x, "y_mm": y},
                "end": {"x_mm": x2, "y_mm": y2},
            },
        )
    response = add_slab_at(client, 1000, 1000)
    (panel,) = response["view"]["panels"]
    assert (panel["shape"], panel["suggested_type"], panel["type_text"]) == (
        "irregular",
        "irregular",
        "irregular",
    )
    assert (panel["lx_text"], panel["ly_text"]) == (None, None)
    assert panel["note"] == "irregular panel: add a beam to split it into rectangular panels"
    assert response["view"]["slabs"][0]["slab_type"] == "irregular"
    refused = command(
        client,
        {"type": "set_property", "ids": ["S1"], "field": "slab_type", "value": "two_way"},
        status=422,
    )
    assert refused["detail"].startswith("S1: the panel is not rectangular")


def test_walls_in_the_view(client: TestClient) -> None:
    response = command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S1",
            "storey_to": "S2",
            "points": [
                {"x_mm": 0, "y_mm": 0},
                {"x_mm": 6000, "y_mm": 0},
                {"x_mm": 6000, "y_mm": 4500},
            ],
            "is_core": True,
        },
    )
    (wall,) = response["view"]["walls"]
    assert wall["id"] == wall["label_text"] == "W1"
    assert (wall["size_text"], wall["note_text"]) == ("200", "(core)")
    assert wall["storey_ids"] == ["S1", "S2"]
    assert wall["nodes"] == ["N1", "N2", "N3"]
    assert wall["outlines"] == [
        [
            {"x_mm": 0, "y_mm": -100},
            {"x_mm": 6000, "y_mm": -100},
            {"x_mm": 6000, "y_mm": 100},
            {"x_mm": 0, "y_mm": 100},
        ],
        [
            {"x_mm": 6100, "y_mm": 0},
            {"x_mm": 6100, "y_mm": 4500},
            {"x_mm": 5900, "y_mm": 4500},
            {"x_mm": 5900, "y_mm": 0},
        ],
    ]
    assert wall["label_point"] == {"x_mm": 3000, "y_mm": 0}  # middle of the longest segment
    assert wall["text_angle_deg"] == 0
    assert wall["status"] == "not_designed"


def test_wall_closes_a_panel_with_beams(client: TestClient) -> None:
    command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S1",
            "points": [{"x_mm": 0, "y_mm": 0}, {"x_mm": 6000, "y_mm": 0}],
        },
    )
    for start, end in (((6000, 0), (6000, 4500)), ((6000, 4500), (0, 4500)), ((0, 4500), (0, 0))):
        command(
            client,
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x_mm": start[0], "y_mm": start[1]},
                "end": {"x_mm": end[0], "y_mm": end[1]},
            },
        )
    response = add_slab_at(client, 1000, 1000)
    assert response["view"]["slabs"][0]["boundary"] == ["W1", "B1", "B2", "B3"]


def test_overlapping_wall_is_422_and_changes_nothing(client: TestClient) -> None:
    body: dict[str, Any] = {
        "type": "add_wall",
        "storey_from": "S1",
        "points": [{"x_mm": 0, "y_mm": 0}, {"x_mm": 6000, "y_mm": 0}],
    }
    command(client, body)
    before = call(client, "GET", "project/current")
    shifted = {**body, "points": [{"x_mm": 3000, "y_mm": 0}, {"x_mm": 9000, "y_mm": 0}]}
    assert command(client, shifted, status=422)["detail"] == (
        "W2 overlaps W1 (collinear walls sharing a length on overlapping storeys)"
    )
    assert call(client, "GET", "project/current") == before


def test_wall_undo_and_delete_with_its_slab(client: TestClient) -> None:
    command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S1",
            "points": [{"x_mm": 0, "y_mm": 0}, {"x_mm": 6000, "y_mm": 0}],
        },
    )
    for start, end in (((6000, 0), (6000, 4500)), ((6000, 4500), (0, 4500)), ((0, 4500), (0, 0))):
        command(
            client,
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x_mm": start[0], "y_mm": start[1]},
                "end": {"x_mm": end[0], "y_mm": end[1]},
            },
        )
    add_slab_at(client, 1000, 1000)
    preview = command(client, {"type": "delete_elements", "ids": ["W1"], "dry_run": True})
    assert preview["preview"]["dependents"] == ["S1"]
    deleted = command(client, {"type": "delete_elements", "ids": ["W1"]})
    assert deleted["view"]["walls"] == [] and deleted["view"]["slabs"] == []
    assert deleted["view"]["panels"] == []
    restored = call(client, "POST", "undo")
    assert [w["id"] for w in restored["view"]["walls"]] == ["W1"]
    assert [s["id"] for s in restored["view"]["slabs"]] == ["S1"]
    assert project_of(restored).elements[0].kind == "wall"


# --- cantilever slabs (spec 10 step 3c) ----------------------------------------------------


def corners(polygon: list[dict[str, float]]) -> set[tuple[float, float]]:
    return {(p["x_mm"], p["y_mm"]) for p in polygon}


def cantilever(client: TestClient, status: int = 200, **fields: Any) -> Any:
    body = {
        "type": "add_cantilever_slab",
        "storey_id": "S1",
        "support": "B3",
        "projection": 1500,
        "toward_x_mm": 3000,
        "toward_y_mm": 5500,
        **fields,
    }
    return command(client, body, status)


def test_cantilever_slab_in_the_view(client: TestClient) -> None:
    bay(client)  # B3 runs (6000, 4500) → (0, 4500)
    add_slab_at(client, 1000, 1000)
    response = cantilever(client)
    assert response["created"] == ["S2"]
    slab = response["view"]["slabs"][1]
    assert (slab["id"], slab["is_cantilever"], slab["type_text"], slab["note_text"]) == (
        "S2",
        True,
        "cantilever",
        "(cant.)",
    )
    # Outer edge 115 + 1500 = 1615 from the centreline (founder check).
    assert corners(slab["polygon"]) == {(0, 4615), (6000, 4615), (6000, 6115), (0, 6115)}
    assert slab["label_point"] == {"x_mm": 3000, "y_mm": 5365}
    assert slab["issue"] is None
    assert len(response["view"]["panels"]) == 1  # a cantilever is not a panel


def test_cantilever_projection_in_metres(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    bay(client)
    add_slab_at(client, 1000, 1000)
    slab = cantilever(client, projection=1.5)["view"]["slabs"][1]
    assert corners(slab["polygon"]) == {(0, 4615), (6000, 4615), (6000, 6115), (0, 6115)}


def test_refused_cantilever_slabs_change_nothing(client: TestClient) -> None:
    bay(client)
    before = call(client, "GET", "project/current")
    assert cantilever(client, status=422)["detail"] == (
        "S1 is a cantilever slab with no back slab across B3"
    )
    add_slab_at(client, 1000, 1000)
    before = call(client, "GET", "project/current")
    assert cantilever(client, status=422, toward_y_mm=3000)["detail"] == (
        "S2 overlaps a panel on storey S1: place a slab inside the panel instead"
    )
    assert cantilever(client, status=404, support="B9")["detail"] == "no element B9"
    assert call(client, "GET", "project/current") == before


def test_cantilever_slab_follows_the_grid_undo_and_reopen(
    client: TestClient, tmp_path: Path
) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    placed = cantilever(client)
    lines = [{**line, "offset": 5000} if line["label"] == "2" else line for line in GRID["lines"]]
    moved = call(client, "PUT", "project/grids/G1", {"lines": lines})
    assert corners(moved["view"]["slabs"][1]["polygon"]) == {
        (0, 5115),
        (6000, 5115),
        (6000, 6615),
        (0, 6615),
    }
    assert call(client, "POST", "undo")["view"]["slabs"] == placed["view"]["slabs"]
    assert call(client, "POST", "undo")["view"]["slabs"][1:] == []
    assert call(client, "POST", "redo")["view"]["slabs"] == placed["view"]["slabs"]
    call(client, "POST", "project/save")
    call(client, "POST", "project/close")
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    reopened = call(client, "GET", "project/grids-storeys")
    assert reopened["view"]["slabs"] == placed["view"]["slabs"]


def test_deleting_the_back_slab_warns_and_leaves_an_issue(client: TestClient) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    cantilever(client)
    preview = command(client, {"type": "delete_elements", "ids": ["S1"], "dry_run": True})
    assert preview["preview"]["warnings"] == ["S2 will become an unsupported cantilever slab"]
    after = command(client, {"type": "delete_elements", "ids": ["S1"]})
    (slab,) = after["view"]["slabs"]
    assert slab["issue"] == "S2 is a cantilever slab with no back slab across B3"


def test_deleting_the_supporting_beam_lists_the_cantilever_slab(client: TestClient) -> None:
    bay(client)
    add_slab_at(client, 1000, 1000)
    cantilever(client)
    before = call(client, "GET", "project/current")
    preview = command(client, {"type": "delete_elements", "ids": ["B3"], "dry_run": True})
    assert preview["preview"] == {
        "elements": ["B3"],
        "dependents": ["S1", "S2"],  # the bay's slab and the cantilever off B3
        "loads": [],
        "warnings": [],
    }
    assert call(client, "GET", "project/current") == before
    deleted = command(client, {"type": "delete_elements", "ids": ["B3"]})
    assert deleted["history"]["undo_label"] == "Delete B3 (+2 dependents)"
    assert deleted["view"]["slabs"] == []
