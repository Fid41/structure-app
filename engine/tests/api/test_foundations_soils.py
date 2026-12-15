"""Foundations and soils through the API (spec 10 step 4): soil depths in the project length
unit, the view's footprints and soil texts, undo/redo, save and reopen, refusals."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.history import model_state

from .test_commands import SOIL, call, command, open_with_grid, project_of
from .test_project import TOKEN, post


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


def columns(client: TestClient, unit_mm: float = 1.0) -> None:
    """C1 at A/1, C2 at B/1 (S1-S2), C3 at B/2 on S2 only; soil SP1."""
    for x, y, storey_to in ((0, 0, "S2"), (6000, 0, "S2"), (6000, 4500, None)):
        body: dict[str, Any] = {
            "type": "add_column",
            "at": {"x": x / unit_mm, "y": y / unit_mm},
            "storey_from": "S1" if storey_to else "S2",
        }
        if storey_to:
            body["storey_to"] = storey_to
        command(client, body)
    command(client, {"type": "add_soil", **SOIL})


def foundation(kind: str, *supports: str, soil: str = "SP1") -> dict[str, Any]:
    return {
        "type": "add_foundation",
        "foundation_type": kind,
        "supports": list(supports),
        "soil_ref": soil,
    }


def test_pads_under_two_columns_in_one_undo(client: TestClient) -> None:
    columns(client)
    response = command(client, foundation("pad", "C1", "C2"))
    assert response["created"] == ["F1", "F2"]
    assert response["history"]["undo_label"] == "Add 2 pads (F1, F2)"
    undone = call(client, "POST", "undo")
    assert [e.id for e in project_of(undone).elements] == ["C1", "C2", "C3"]
    redone = call(client, "POST", "redo")
    assert model_state(project_of(redone)) == model_state(project_of(response))


def test_view_footprint_and_texts(client: TestClient) -> None:
    columns(client)
    view = command(client, foundation("pad", "C1"))["view"]
    (f1,) = view["foundations"]
    assert f1 == {
        "id": "F1",
        "label_text": "F1",
        "type_text": "pad",
        "note_text": "not sized",
        "foundation_type": "pad",
        "supports": ["C1"],
        "soil_ref": "SP1",
        "soil_text": "Laterite",
        "storey_id": "S1",
        # default column 230 × 230 grown by 500 each side
        "outlines": [
            [
                {"x_mm": -615, "y_mm": -615},
                {"x_mm": 615, "y_mm": -615},
                {"x_mm": 615, "y_mm": 615},
                {"x_mm": -615, "y_mm": 615},
            ]
        ],
        "outline_roles": ["footing"],  # spec 22 step 2d (additive)
        "outline_tops_mm": [-500],  # spec 22 step 2d (additive): the top of each outline
        "label_point": {"x_mm": 0, "y_mm": -365},
        "text_angle_deg": 0,
        "status": "not_designed",
        # 3D display levels (spec 13 step 1): SP1 has no founding depth, so the 1000 mm
        # display default below the base level (0) and a 500 mm pad, drawn ghosted
        "bottom_mm": -1000,
        "top_mm": -500,
        "depth_assumed": True,
    }
    assert view["soils"][0]["used_by"] == ["F1"]


def test_combined_footprint_through_the_api(client: TestClient) -> None:
    columns(client)
    (f1,) = command(client, foundation("combined", "C1", "C2"))["view"]["foundations"]
    corners = [(p["x_mm"], p["y_mm"]) for p in f1["outlines"][0]]
    assert corners == [(-615, -615), (6615, -615), (6615, 615), (-615, 615)]


def test_soil_view_in_mm(client: TestClient) -> None:
    body = {"type": "add_soil", **SOIL, "founding_depth": 1200, "groundwater_depth": 0}
    (soil,) = command(client, body)["view"]["soils"]
    assert soil == {
        "id": "SP1",
        "name": "Laterite",
        "bearing_capacity_kPa": 150,
        "unit_weight_kN_per_m3": 19,
        "founding_depth": 1200,
        "groundwater_depth": 0,
        "bearing_text": "150.0 kPa",
        "unit_weight_text": "19.0 kN/m³",
        "founding_depth_text": "1200",
        "founding_level_text": "\N{MINUS SIGN}1.200",
        "groundwater_depth_text": "0",
        "groundwater_level_text": "\N{PLUS-MINUS SIGN}0.000",
        "allowable_basis": "gross",
        "used_by": [],
    }


def test_soil_depths_in_metres_are_stored_as_whole_mm(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    body = {"type": "add_soil", **SOIL, "founding_depth": 1.1, "groundwater_depth": 0.6}
    response = command(client, body)
    stored = project_of(response).soils[0]
    assert (stored.founding_depth_mm, stored.groundwater_depth_mm) == (1100, 600)
    soil = response["view"]["soils"][0]
    assert (soil["founding_depth"], soil["founding_depth_text"]) == (1.1, "1.100")
    assert soil["founding_level_text"] == "\N{MINUS SIGN}1.100"
    assert soil["groundwater_depth_text"] == "0.600"


def test_founding_level_is_below_the_base_level(client: TestClient) -> None:
    command(client, {"type": "add_soil", **SOIL, "founding_depth": 1200})
    view = call(client, "POST", "project/storeys/base-level", {"base_level_m": -0.3})["view"]
    assert view["soils"][0]["founding_level_text"] == "\N{MINUS SIGN}1.500"


def test_soil_without_depths_has_no_depth_texts(client: TestClient) -> None:
    (soil,) = command(client, {"type": "add_soil", **SOIL})["view"]["soils"]
    assert [soil[k] for k in ("founding_depth", "founding_depth_text", "founding_level_text")] == [
        None,
        None,
        None,
    ]
    assert soil["groundwater_level_text"] is None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"founding_depth": 1200.5}, "1200.5 mm: use whole millimetres"),
        ({"founding_depth": 0}, "greater than 0"),
        ({"groundwater_depth": -1}, "greater than or equal to 0"),
    ],
)
def test_bad_soil_depths_are_refused(
    client: TestClient, fields: dict[str, Any], message: str
) -> None:
    detail = command(client, {"type": "add_soil", **SOIL, **fields}, 422)["detail"]
    assert message in str(detail)
    assert call(client, "GET", "project/grids-storeys")["view"]["soils"] == []


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (foundation("combined", "C1"), "F1: a combined footing sits under two columns (got 1: C1)"),
        (foundation("strip", "C1"), "F1: a strip footing sits under walls, not C1"),
        (
            foundation("pad", "C3"),
            "F1: C3 does not reach the lowest storey (S1); foundations go under supports at the"
            " lowest storey",
        ),
        (foundation("pad", "C1", soil="SP9"), "F1: unknown soil SP9"),
    ],
)
def test_refused_foundations_change_nothing(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    columns(client)
    before = call(client, "GET", "project/grids-storeys")["project"]
    assert command(client, body, 422)["detail"] == message
    assert call(client, "GET", "project/grids-storeys")["project"] == before


def test_second_foundation_on_a_column_is_refused(client: TestClient) -> None:
    columns(client)
    command(client, foundation("pad", "C1"))
    detail = command(client, foundation("combined", "C2", "C1"), 422)["detail"]
    assert detail == "F2: C1 already sits on F1 (one foundation per column or wall)"


def test_multi_select_type_and_soil_edit_is_one_undo(client: TestClient) -> None:
    columns(client)
    command(client, {"type": "add_soil", **SOIL, "name": "Sand"})
    command(client, foundation("pad", "C1", "C2"))
    edit = {"type": "set_property", "ids": ["F1", "F2"], "field": "soil_ref", "value": "SP2"}
    response = command(client, edit)
    assert response["history"]["undo_label"] == "Edit 2 elements: soil_ref"
    assert [f["soil_text"] for f in response["view"]["foundations"]] == ["Sand", "Sand"]
    assert [s["used_by"] for s in response["view"]["soils"]] == [[], ["F1", "F2"]]
    undone = call(client, "POST", "undo")
    assert [f["soil_ref"] for f in undone["view"]["foundations"]] == ["SP1", "SP1"]
    bad = {"type": "set_property", "ids": ["F1"], "field": "foundation_type", "value": "strip"}
    assert command(client, bad, 422)["detail"] == "F1: a strip footing sits under walls, not C1"


def test_deleting_a_column_takes_its_pad_and_undo_restores(client: TestClient) -> None:
    columns(client)
    command(client, foundation("pad", "C1"))
    preview = command(client, {"type": "delete_elements", "ids": ["C1"], "dry_run": True})
    assert preview["preview"]["dependents"] == ["F1"]
    deleted = command(client, {"type": "delete_elements", "ids": ["C1"]})
    assert deleted["view"]["foundations"] == []
    undone = call(client, "POST", "undo")
    assert [f["id"] for f in undone["view"]["foundations"]] == ["F1"]


def test_soil_in_use_cannot_be_deleted(client: TestClient) -> None:
    columns(client)
    command(client, foundation("pad", "C1"))
    detail = command(client, {"type": "delete_soil", "id": "SP1"}, 422)["detail"]
    assert detail == "soil SP1 is used by F1; change them first"


def test_soil_edit_undoes_and_redoes(client: TestClient) -> None:
    command(client, {"type": "add_soil", **SOIL})
    edited = command(client, {"type": "edit_soil", "id": "SP1", **SOIL, "groundwater_depth": 800})
    assert edited["history"]["undo_label"] == "Edit soil SP1"
    undone = call(client, "POST", "undo")
    assert project_of(undone).soils[0].groundwater_depth_mm is None
    redone = call(client, "POST", "redo")
    assert project_of(redone).soils[0].groundwater_depth_mm == 800


def test_foundations_and_soils_save_and_reopen(client: TestClient, tmp_path: Path) -> None:
    columns(client)
    command(
        client,
        {
            "type": "edit_soil",
            "id": "SP1",
            **SOIL,
            "founding_depth": 1500,
            "groundwater_depth": 900,
        },
    )
    command(client, foundation("combined", "C1", "C2"))
    before = call(client, "GET", "project/grids-storeys")
    assert post(client, "close").status_code == 200
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    after = call(client, "GET", "project/grids-storeys")
    assert model_state(project_of(after)) == model_state(project_of(before))
    assert after["view"]["foundations"] == before["view"]["foundations"]
    assert after["view"]["soils"] == before["view"]["soils"]


# --- partial soil edits (spec 10 step 4b, founder) ------------------------------------------


def edit(client: TestClient, status: int = 200, **fields: Any) -> Any:
    return command(client, {"type": "edit_soil", "id": "SP1", **fields}, status)


def test_editing_the_name_keeps_the_depths(client: TestClient) -> None:
    command(
        client,
        {"type": "add_soil", **SOIL, "founding_depth": 1200, "groundwater_depth": 800},
    )
    response = edit(client, name="Red laterite")
    stored = project_of(response).soils[0]
    assert stored.name == "Red laterite"
    assert (stored.founding_depth_mm, stored.groundwater_depth_mm) == (1200, 800)
    assert stored.bearing_capacity_kPa == 150
    assert response["history"]["undo_label"] == "Edit soil SP1"


def test_null_clears_a_depth_and_undo_restores_it(client: TestClient) -> None:
    command(client, {"type": "add_soil", **SOIL, "groundwater_depth": 800})
    cleared = project_of(edit(client, groundwater_depth=None)).soils[0]
    assert (cleared.groundwater_depth_mm, cleared.name) == (None, "Laterite")
    undone = project_of(call(client, "POST", "undo")).soils[0]
    assert undone.groundwater_depth_mm == 800


def test_partial_depth_in_metres_is_stored_as_whole_mm(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "m.mtsd", unit="m")
    command(client, {"type": "add_soil", **SOIL, "founding_depth": 1.2})
    stored = project_of(edit(client, groundwater_depth=1.1)).soils[0]
    assert (stored.founding_depth_mm, stored.groundwater_depth_mm) == (1200, 1100)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "give at least one field to change"),
        ({"name": None}, "name cannot be cleared"),
        ({"bearing_capacity_kPa": None}, "bearing_capacity_kPa cannot be cleared"),
        ({"unit_weight_kN_per_m3": None}, "unit_weight_kN_per_m3 cannot be cleared"),
        ({"founding_depth": 0}, "greater than 0"),
    ],
)
def test_bad_partial_edits_are_refused(
    client: TestClient, fields: dict[str, Any], message: str
) -> None:
    command(client, {"type": "add_soil", **SOIL, "founding_depth": 1200})
    before = call(client, "GET", "project/grids-storeys")["project"]["soils"]
    assert message in str(edit(client, 422, **fields)["detail"])
    assert call(client, "GET", "project/grids-storeys")["project"]["soils"] == before


def test_soil_allowable_basis_is_sent_edited_and_shown(client: TestClient) -> None:
    (soil,) = command(client, {"type": "add_soil", **SOIL, "allowable_basis": "net"})["view"][
        "soils"
    ]
    assert soil["allowable_basis"] == "net"
    edit = {"type": "edit_soil", "id": "SP1", "allowable_basis": "gross"}
    (soil,) = command(client, edit)["view"]["soils"]
    assert soil["allowable_basis"] == "gross" and soil["name"] == "Laterite"
    cleared = {"type": "edit_soil", "id": "SP1", "allowable_basis": None}
    assert "cannot be cleared" in str(command(client, cleared, 422)["detail"])
