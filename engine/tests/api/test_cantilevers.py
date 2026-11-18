"""Cantilever beams (spec 10 step 2d): a free end typed as a length, the support rule
(placement refuses an unheld cantilever), the delete warning, the plan view, the explorer,
grid edits that keep the cantilever's length, undo."""

import math
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.history import model_state
from engine.model.elements import Beam
from engine.model.project import Project
from engine.validation.cantilevers import (
    IN_LINE_TOLERANCE_deg,
    cantilever_issues,
    is_cantilever,
)

from .test_commands import GRID, call, command, element, open_with_grid, project_of
from .test_project import TOKEN

REFUSED = "B2 is a cantilever with no back span or moment support"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


def view(response: Any) -> Any:
    return response["view"]


def beam_plan(response: Any, beam_id: str) -> Any:
    return next(b for b in view(response)["beams"] if b["id"] == beam_id)


def back_span(client: TestClient) -> None:
    """B1 from A/1 to B/1 on S1 (no columns)."""
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"x": 0, "y": 0},
            "end": {"x": 6000, "y": 0},
        },
    )


def cantilever(
    client: TestClient,
    start: dict[str, Any],
    toward: tuple[float, float],
    length: float,
    along: dict[str, str] | None = None,
    status: int = 200,
) -> Any:
    end: dict[str, Any] = {"toward_x_mm": toward[0], "toward_y_mm": toward[1], "length": length}
    if along is not None:
        end["along"] = along
    body = {"type": "add_beam", "storey_id": "S1", "start": start, "end": end}
    return command(client, body, status)


def tip(project: Project, beam_id: str) -> tuple[float, float]:
    beam = element(project, beam_id)
    node = next(n for n in project.nodes if n.id == beam.end_node)
    return node.x_mm, node.y_mm


def length_mm(project: Project, beam_id: str) -> float:
    beam = element(project, beam_id)
    nodes = {n.id: n for n in project.nodes}
    a, b = nodes[beam.start_node], nodes[beam.end_node]
    return math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)


# --- placement ---------------------------------------------------------------------------


def test_cantilever_off_an_in_line_back_span_is_accepted(client: TestClient) -> None:
    back_span(client)
    root = element(project_of(call(client, "GET", "project/current")), "B1").end_node
    placed = cantilever(client, {"node": root}, (9000, 10), 1500)
    project = project_of(placed)
    beam = element(project, "B2")
    assert beam.end_condition == "free"
    assert is_cantilever(project, beam)
    # toward (9000, 10): direction from B/1 (6000, 0), length 1500
    d = math.hypot(3000, 10)
    assert tip(project, "B2") == pytest.approx((6000 + 1500 * 3000 / d, 1500 * 10 / d))
    assert placed["created"] == ["B2"]
    assert placed["history"]["undo_label"] == "Add beam B2"
    assert cantilever_issues(project) == ()


def test_tip_node_has_no_grid_lines_even_on_a_grid_line(client: TestClient) -> None:
    back_span(client)
    placed = cantilever(client, {"x": 6000, "y": 0}, (8000, 0), 1500)
    project = project_of(placed)
    node = next(n for n in project.nodes if n.id == element(project, "B2").end_node)
    assert (node.x_mm, node.y_mm) == (7500, 0)
    assert node.grid_lines == ()  # it follows its start node, not line 1


def test_along_a_grid_line_ignores_the_cursor_offset(client: TestClient) -> None:
    back_span(client)
    placed = cantilever(
        client, {"x": 6000, "y": 0}, (9000, 400), 1500, along={"grid_id": "G1", "label": "1"}
    )
    assert tip(project_of(placed), "B2") == pytest.approx((7500, 0))


def test_along_takes_the_sense_of_the_cursor(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 0}, "storey_from": "S1"})
    placed = cantilever(
        client, {"x": 0, "y": 0}, (-50, -2000), 1200, along={"grid_id": "G1", "label": "A"}
    )
    assert tip(project_of(placed), "B1") == pytest.approx((0, -1200))


def test_along_on_a_skewed_grid_follows_the_line(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    lines = [{"label": "P", "axis": "x", "offset": 0}, {"label": "Q", "axis": "y", "offset": 0}]
    call(
        client,
        "POST",
        "project/grids",
        {"grid_type": "skewed", "angle_deg": 30, "origin_x": 20000, "origin_y": 0, "lines": lines},
    )
    command(client, {"type": "add_column", "at": {"x": 20000, "y": 0}, "storey_from": "S1"})
    # line Q (y axis) runs along the grid's u axis: (cos 30°, sin 30°)
    placed = cantilever(
        client, {"x": 20000, "y": 0}, (21000, 900), 2000, along={"grid_id": "G2", "label": "Q"}
    )
    expected = (20000 + 2000 * math.cos(math.radians(30)), 2000 * math.sin(math.radians(30)))
    assert tip(project_of(placed), "B1") == pytest.approx(expected)


def test_cantilever_off_a_column_is_accepted(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 4500}, "storey_from": "S1"})
    placed = cantilever(client, {"x": 0, "y": 4500}, (-1000, 4500), 1200)
    assert cantilever_issues(project_of(placed)) == ()


def test_column_on_another_storey_does_not_hold_it(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 4500}, "storey_from": "S2"})
    response = cantilever(client, {"x": 0, "y": 4500}, (-1000, 4500), 1200, status=422)
    assert response["detail"] == "B1 is a cantilever with no back span or moment support"


def test_cantilever_off_a_wall_is_accepted(client: TestClient) -> None:
    command(
        client,
        {
            "type": "add_wall",
            "storey_from": "S1",
            "points": [{"x": 0, "y": 0}, {"x": 0, "y": 4500}],
        },
    )
    placed = cantilever(client, {"x": 0, "y": 4500}, (0, 9000), 1000)
    assert cantilever_issues(project_of(placed)) == ()


def test_lone_cantilever_is_refused_and_nothing_changes(client: TestClient) -> None:
    before = call(client, "GET", "project/current")
    response = cantilever(client, {"x": 0, "y": 0}, (-1000, 0), 1500, status=422)
    assert response["detail"] == "B1 is a cantilever with no back span or moment support"
    assert call(client, "GET", "project/current")["project"] == before["project"]


def test_perpendicular_beam_without_a_column_does_not_hold_it(client: TestClient) -> None:
    back_span(client)  # along line 1, ending at B/1
    response = cantilever(client, {"x": 6000, "y": 0}, (6000, -2000), 1500, status=422)
    assert response["detail"] == REFUSED


def test_in_line_tolerance_is_one_degree(client: TestClient) -> None:
    assert IN_LINE_TOLERANCE_deg == 1.0
    back_span(client)
    inside = math.radians(0.99)
    cantilever(
        client, {"x": 6000, "y": 0}, (6000 + 1000 * math.cos(inside), 1000 * math.sin(inside)), 1500
    )
    call(client, "POST", "undo")
    outside = math.radians(1.01)
    response = cantilever(
        client,
        {"x": 6000, "y": 0},
        (6000 + 1000 * math.cos(outside), 1000 * math.sin(outside)),
        1500,
        status=422,
    )
    assert response["detail"] == REFUSED


def test_free_end_typed_in_m_gives_the_same_tip(tmp_path: Path) -> None:
    tips = []
    for unit, length in (("mm", 1500), ("m", 1.5)):
        client = TestClient(create_app(TOKEN))
        open_with_grid(client, tmp_path / f"job-{unit}.mtsd", unit)
        command(client, {"type": "add_column", "at": {"x_mm": 0, "y_mm": 0}, "storey_from": "S1"})
        placed = cantilever(client, {"x_mm": 0, "y_mm": 0}, (-3000, 0), length)
        tips.append(tip(project_of(placed), "B1"))
        call(client, "POST", "project/close")
    assert tips == [(-1500, 0), (-1500, 0)]


@pytest.mark.parametrize(
    ("end", "message"),
    [
        ({"toward_x_mm": 6000, "toward_y_mm": 0.5, "length": 1500}, "point away from the start"),
        (
            {
                "toward_x_mm": 9000,
                "toward_y_mm": 0,
                "length": 1500,
                "along": {"grid_id": "G1", "label": "A"},
            },
            "grid line A (G1) does not pass through the start point",
        ),
        (
            {
                "toward_x_mm": 9000,
                "toward_y_mm": 0,
                "length": 1500,
                "along": {"grid_id": "G1", "label": "Z"},
            },
            "no grid line Z in grid G1",
        ),
    ],
)
def test_bad_free_ends_are_422(client: TestClient, end: dict[str, Any], message: str) -> None:
    back_span(client)
    body = {"type": "add_beam", "storey_id": "S1", "start": {"x": 6000, "y": 0}, "end": end}
    assert message in command(client, body, 422)["detail"]


@pytest.mark.parametrize("length", [0, -1500])
def test_length_must_be_positive(client: TestClient, length: float) -> None:
    back_span(client)
    end = {"toward_x_mm": 9000, "toward_y_mm": 0, "length": length}
    body = {"type": "add_beam", "storey_id": "S1", "start": {"x": 6000, "y": 0}, "end": end}
    command(client, body, 422)


def test_undo_and_redo_a_cantilever(client: TestClient) -> None:
    back_span(client)
    before = project_of(call(client, "GET", "project/current"))
    placed = project_of(cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500))
    undone = call(client, "POST", "undo")
    assert undone["history"]["redo_label"] == "Add beam B2"
    assert model_state(project_of(undone)) == model_state(before)
    redone = project_of(call(client, "POST", "redo"))
    assert model_state(redone) == model_state(placed)


def test_cantilever_saves_and_reopens(client: TestClient, tmp_path: Path) -> None:
    back_span(client)
    cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)
    call(client, "POST", "project/close")
    reopened = call(client, "POST", "project/open", {"path": str(tmp_path / "job.mtsd")})
    assert element(project_of(reopened), "B2").end_condition == "free"


# --- derived state -----------------------------------------------------------------------


def test_column_on_the_tip_makes_it_an_ordinary_beam_and_back(client: TestClient) -> None:
    back_span(client)
    placed = project_of(cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500))
    tip_node = element(placed, "B2").end_node
    propped = command(client, {"type": "add_column", "at": {"node": tip_node}, "storey_from": "S1"})
    assert not is_cantilever(project_of(propped), element(project_of(propped), "B2"))
    assert beam_plan(propped, "B2")["is_cantilever"] is False
    gone = command(client, {"type": "delete_elements", "ids": ["C1"]})
    assert is_cantilever(project_of(gone), element(project_of(gone), "B2"))


def test_snapped_ends_are_supported(client: TestClient) -> None:
    back_span(client)
    beam: Beam = element(project_of(call(client, "GET", "project/current")), "B1")
    assert beam.end_condition == "supported"


def test_plan_view_marks_the_free_end(client: TestClient) -> None:
    back_span(client)
    placed = cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)
    plan = beam_plan(placed, "B2")
    assert plan["is_cantilever"] is True
    assert plan["free_end"] == {"x_mm": 7500, "y_mm": 0}
    assert plan["note_text"] == "(cant.)"
    assert plan["label_text"] == "B2"
    assert plan["size_text"] == "230×450"
    ordinary = beam_plan(placed, "B1")
    assert (ordinary["is_cantilever"], ordinary["free_end"], ordinary["note_text"]) == (
        False,
        None,
        None,
    )


def test_explorer_detail_says_cantilever(client: TestClient) -> None:
    back_span(client)
    placed = cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)

    def rows(node: Any) -> list[Any]:
        return [node, *(r for child in node["children"] for r in rows(child))]

    details = {
        r["label"]: r["detail"] for r in rows(view(placed)["tree"]) if r["kind"] == "element"
    }
    assert details == {"B1": "230 × 450 mm", "B2": "230 × 450 mm · cantilever"}


# --- later edits -------------------------------------------------------------------------


def test_delete_preview_warns_without_deleting(client: TestClient) -> None:
    back_span(client)
    cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)
    preview = command(client, {"type": "delete_elements", "ids": ["B1"], "dry_run": True})
    assert preview["preview"] == {
        "elements": ["B1"],
        "dependents": [],
        "loads": [],
        "warnings": ["B2 will become an unsupported cantilever"],
    }
    deleted = project_of(command(client, {"type": "delete_elements", "ids": ["B1"]}))
    assert [e.id for e in deleted.elements] == ["B2"]  # kept, now a spec 12 issue
    assert cantilever_issues(deleted) == (("B2", REFUSED),)


def test_delete_preview_warns_when_the_root_column_goes(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 0, "y": 4500}, "storey_from": "S1"})
    cantilever(client, {"x": 0, "y": 4500}, (-1000, 4500), 1200)
    preview = command(client, {"type": "delete_elements", "ids": ["C1"], "dry_run": True})
    assert preview["preview"]["warnings"] == ["B1 will become an unsupported cantilever"]


def test_deleting_the_cantilever_itself_gives_no_warning(client: TestClient) -> None:
    back_span(client)
    cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)
    preview = command(client, {"type": "delete_elements", "ids": ["B1", "B2"], "dry_run": True})
    assert preview["preview"]["warnings"] == []


def test_grid_spacing_change_keeps_the_cantilever_length(client: TestClient) -> None:
    back_span(client)
    cantilever(client, {"x": 6000, "y": 0}, (9000, 0), 1500)
    before = project_of(call(client, "GET", "project/current"))
    lines = [{**line, "offset": 7500} if line["label"] == "B" else line for line in GRID["lines"]]
    moved = project_of(call(client, "PUT", "project/grids/G1", {"lines": lines}))
    assert tip(moved, "B2") == pytest.approx((9000, 0))
    assert length_mm(moved, "B2") == pytest.approx(1500)
    undone = project_of(call(client, "POST", "undo"))
    assert model_state(undone) == model_state(before)


def test_moving_the_root_line_sideways_carries_the_tip(client: TestClient) -> None:
    command(client, {"type": "add_column", "at": {"x": 6000, "y": 4500}, "storey_from": "S1"})
    cantilever(client, {"x": 6000, "y": 4500}, (6000, 9000), 2000)
    lines = [{**line, "offset": 5000} if line["label"] == "2" else line for line in GRID["lines"]]
    moved = project_of(call(client, "PUT", "project/grids/G1", {"lines": lines}))
    assert tip(moved, "B1") == pytest.approx((6000, 7000))
