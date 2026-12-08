"""Load commands through POST /commands and GET /project/loads (spec 14 step 1b): area,
line (with the wall helper) and point loads, load types, editing and deleting, the loads
library with reapply, undo/redo, save/reopen, refusals that change nothing. Two bays
0-6000-12000 × 0-4500 of beams on Ground, a slab in each, columns at the four left-bay
corners spanning Ground and First."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app

from .test_commands import URL, call, command, open_with_grid, project_of
from .test_project import HEADERS, TOKEN, post


def two_bays(client: TestClient) -> dict[str, str]:
    ids: dict[str, str] = {}
    for name, (x, y) in {
        "C1": (0, 0),
        "C2": (6000, 0),
        "C3": (6000, 4500),
        "C4": (0, 4500),
    }.items():
        made = command(
            client,
            {
                "type": "add_column",
                "at": {"x_mm": x, "y_mm": y},
                "storey_from": "S1",
                "storey_to": "S2",
            },
        )
        ids[name] = made["created"][0]
    lines = {
        "B_bottom_left": (0, 0, 6000, 0),
        "B_mid": (6000, 0, 6000, 4500),
        "B_left": (0, 0, 0, 4500),
        "B_top_left": (0, 4500, 6000, 4500),
        "B_bottom_right": (6000, 0, 12000, 0),
        "B_right": (12000, 0, 12000, 4500),
        "B_top_right": (6000, 4500, 12000, 4500),
    }
    for name, (x1, y1, x2, y2) in lines.items():
        made = command(
            client,
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x_mm": x1, "y_mm": y1},
                "end": {"x_mm": x2, "y_mm": y2},
            },
        )
        ids[name] = made["created"][0]
    for name, x in (("left", 3000), ("right", 9000)):
        made = command(
            client, {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": x, "y_mm": 2000}}
        )
        ids[name] = made["created"][0]
    return ids


@pytest.fixture
def setup(tmp_path: Path) -> tuple[TestClient, dict[str, str]]:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client, two_bays(client)


def loads(client: TestClient) -> Any:
    return call(client, "GET", "project/loads")


def current(client: TestClient) -> Any:
    return call(client, "GET", "project/current")


def unsaved_state(client: TestClient) -> Any:
    """The open project without its save time (an autosave may land between two reads)."""
    state = current(client)
    del state["project"]["meta"]["modified"]
    return state


def refused(client: TestClient, body: dict[str, Any], status: int, message: str) -> None:
    before = unsaved_state(client)
    response = client.post(f"{URL}/commands", json=body, headers=HEADERS)
    assert response.status_code == status, response.text
    assert message in response.json()["detail"]
    assert unsaved_state(client) == before  # nothing changed, nothing recorded


def test_area_loads_on_several_slabs_in_one_step(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    body = {
        "type": "add_area_loads",
        "slab_ids": [ids["left"], ids["right"]],
        "load_type": "imposed",
        "value_kN_per_m2": 1.5,
        "description": "Office",
    }
    response = command(client, body)
    assert response["created"] == ["L1", "L2"]
    assert response["history"]["undo_label"] == "Add imposed load to 2 slabs"
    stored = project_of(response).loads
    assert [c.id for c in stored.cases] == ["imposed"]  # the hidden case of the type
    assert stored.applied[0].value_N_per_mm2 == pytest.approx(1.5e-3)  # type: ignore[union-attr]
    listed = loads(client)["loads"]
    assert [(x["id"], x["target_id"], x["value"], x["unit"], x["value_text"]) for x in listed] == [
        ("L1", ids["left"], 1.5, "kN/m²", "1.50"),
        ("L2", ids["right"], 1.5, "kN/m²", "1.50"),
    ]
    assert listed[0]["load_type_name"] == "Imposed"
    assert listed[0]["description"] == "Office"
    call(client, "POST", "undo")
    assert loads(client)["loads"] == []
    call(client, "POST", "redo")
    assert len(loads(client)["loads"]) == 2


def test_wall_helper_by_unit_weight_and_by_weight_per_m2(
    setup: tuple[TestClient, dict[str, str]],
) -> None:
    client, ids = setup
    call(
        client,
        "POST",
        "commands",
        {"type": "set_load_types", "selected": ["dead", "imposed", "superimposed_dead"]},
    )
    a = {"mode": "unit_weight", "height": 3000, "thickness_mm": 225, "unit_weight_kN_per_m3": 20}
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_bottom_left"]],
            "load_type": "superimposed_dead",
            "wall": a,
        },
    )
    # 3.0 × 0.225 × 20 = 13.5 kN/m
    first = loads(client)["loads"][0]
    assert (first["value"], first["unit"]) == (pytest.approx(13.5), "kN/m")
    assert first["description"] == "Wall 3000 mm × 225 mm × 20 kN/m³"
    b = {"mode": "area_weight", "height": 3000, "weight_kN_per_m2": 3.6, "openings_percent": 20}
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_top_left"]],
            "load_type": "superimposed_dead",
            "wall": b,
            "description": "Blockwork",
        },
    )
    # 3.0 × 3.6 × (1 - 0.20) = 8.64 kN/m
    second = loads(client)["loads"][1]
    assert second["value"] == pytest.approx(8.64)
    assert second["description"] == "Blockwork: Wall 3000 mm × 3.6 kN/m², less 20 % openings"
    # the last inputs are remembered for the next wall (not a default)
    assert loads(client)["wall_helper_last"] == {
        "mode": "area_weight",
        "height": 3000.0,
        "thickness_mm": None,
        "unit_weight_kN_per_m3": None,
        "weight_kN_per_m2": 3.6,
        "openings_percent": 20.0,
    }


def test_wall_helper_height_in_metres(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd", unit="m")
    beam = command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S1",
            "start": {"x_mm": 0, "y_mm": 0},
            "end": {"x_mm": 6000, "y_mm": 0},
        },
    )["created"][0]
    wall = {"mode": "unit_weight", "height": 3.0, "thickness_mm": 225, "unit_weight_kN_per_m3": 20}
    command(
        client,
        {"type": "add_line_loads", "target_ids": [beam], "load_type": "imposed", "wall": wall},
    )
    assert loads(client)["loads"][0]["value"] == pytest.approx(13.5)
    assert loads(client)["wall_helper_last"]["height"] == pytest.approx(3.0)


def test_point_loads_on_a_beam_and_a_column(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    command(
        client,
        {
            "type": "add_point_load",
            "target_id": ids["B_bottom_left"],
            "load_type": "imposed",
            "value_kN": 25,
            "position": 2000,
        },
    )
    command(
        client,
        {
            "type": "add_point_load",
            "target_id": ids["C2"],
            "load_type": "dead",
            "value_kN": 40,
            "storey_id": "S2",
        },
    )
    beam_load, column_load = loads(client)["loads"]
    assert (
        beam_load["value"],
        beam_load["unit"],
        beam_load["position"],
        beam_load["position_text"],
    ) == (
        25,
        "kN",
        2000,
        "2000",
    )
    assert (column_load["storey_id"], column_load["position"]) == ("S2", None)
    stored = project_of(current(client)).loads.applied
    assert stored[0].value_N == pytest.approx(25e3)  # type: ignore[union-attr]
    point = {"type": "add_point_load", "load_type": "imposed", "value_kN": 10}
    refused(
        client, {**point, "target_id": ids["B_bottom_left"], "position": 7000}, 422, "past the end"
    )
    refused(client, {**point, "target_id": ids["C1"]}, 422, "needs the storey")
    refused(client, {**point, "target_id": ids["B_mid"]}, 422, "needs its position")
    refused(
        client, {**point, "target_id": ids["left"], "position": 0}, 422, "is not a beam or column"
    )


def test_refusals_change_nothing(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    area = {"type": "add_area_loads", "slab_ids": [ids["left"]], "value_kN_per_m2": 2.0}
    refused(client, {**area, "load_type": "wind"}, 422, "wind loads are calculated (spec 16)")
    refused(
        client,
        {**area, "load_type": "roof_imposed"},
        422,
        "Roof imposed is not selected; tick it first",
    )
    refused(client, {**area, "load_type": "imposed", "value_kN_per_m2": 0}, 422, "more than 0")
    refused(
        client, {**area, "load_type": "imposed", "slab_ids": [ids["B_mid"]]}, 422, "is not a slab"
    )
    refused(
        client, {**area, "load_type": "imposed", "slab_ids": ["S99"]}, 404, "unknown element S99"
    )
    line = {"type": "add_line_loads", "target_ids": [ids["B_mid"]], "load_type": "imposed"}
    refused(client, line, 422, "give the load value or the wall inputs")
    refused(
        client,
        {**line, "wall": {"mode": "unit_weight", "height": 3000, "thickness_mm": 225}},
        422,
        "needs its thickness and unit weight",
    )


def test_load_types_cannot_untick_a_used_type(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    response = command(
        client, {"type": "set_load_types", "selected": ["imposed", "wind", "roof_imposed"]}
    )
    assert project_of(response).loads.selected_types == ("dead", "imposed", "roof_imposed", "wind")
    command(
        client,
        {
            "type": "add_area_loads",
            "slab_ids": [ids["left"], ids["right"]],
            "load_type": "imposed",
            "value_kN_per_m2": 2.5,
        },
    )
    refused(
        client,
        {"type": "set_load_types", "selected": ["dead"]},
        422,
        "Imposed is used by 2 loads; delete them first",
    )
    command(client, {"type": "delete_loads", "ids": ["L1", "L2"]})
    response = command(client, {"type": "set_load_types", "selected": []})
    assert project_of(response).loads.selected_types == ("dead",)  # dead always
    assert project_of(response).loads.cases == ()
    combos = call(client, "GET", "project/loads/combinations")["combinations"]
    assert [c["name"] for c in combos] == ["ULS: dead only", "SLS: dead only"]


def test_edit_and_delete_loads(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    command(
        client,
        {
            "type": "add_area_loads",
            "slab_ids": [ids["left"]],
            "load_type": "imposed",
            "value_kN_per_m2": 2.5,
        },
    )
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_mid"]],
            "load_type": "dead",
            "value_kN_per_m": 5,
        },
    )
    command(client, {"type": "edit_loads", "ids": ["L1"], "value": 3.0, "description": "Storage"})
    first = loads(client)["loads"][0]
    assert (first["value"], first["description"]) == (pytest.approx(3.0), "Storage")
    refused(
        client, {"type": "edit_loads", "ids": ["L1", "L2"], "value": 4.0}, 422, "different kinds"
    )
    command(client, {"type": "edit_loads", "ids": ["L1", "L2"], "description": "Checked"})
    assert {x["description"] for x in loads(client)["loads"]} == {"Checked"}
    refused(client, {"type": "delete_loads", "ids": ["L9"]}, 404, "unknown load L9")
    command(client, {"type": "delete_loads", "ids": ["L2"]})
    assert [x["id"] for x in loads(client)["loads"]] == ["L1"]


def test_deleting_an_element_takes_its_loads_and_undo_restores_both(
    setup: tuple[TestClient, dict[str, str]],
) -> None:
    client, ids = setup
    command(
        client,
        {
            "type": "add_area_loads",
            "slab_ids": [ids["left"], ids["right"]],
            "load_type": "imposed",
            "value_kN_per_m2": 2.5,
        },
    )
    command(client, {"type": "delete_elements", "ids": [ids["right"]]})
    assert [x["target_id"] for x in loads(client)["loads"]] == [ids["left"]]
    call(client, "POST", "undo")
    assert [x["target_id"] for x in loads(client)["loads"]] == [ids["left"], ids["right"]]


def test_presets_copy_edit_reapply_and_delete(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    command(client, {"type": "set_load_types", "selected": ["imposed", "superimposed_dead"]})
    office = [
        {"load_type": "superimposed_dead", "value_kN_per_m2": 1.5},
        {"load_type": "imposed", "value_kN_per_m2": 2.5},
    ]
    assert command(client, {"type": "add_preset", "name": "Office floor", "items": office})[
        "created"
    ] == ["LP1"]
    response = command(
        client, {"type": "apply_preset", "id": "LP1", "slab_ids": [ids["left"], ids["right"]]}
    )
    assert response["history"]["undo_label"] == "Apply Office floor to 2 slabs"
    listed = loads(client)
    assert [
        (x["target_id"], x["load_type"], x["value"], x["preset_id"]) for x in listed["loads"]
    ] == [
        (ids["left"], "superimposed_dead", pytest.approx(1.5), "LP1"),
        (ids["left"], "imposed", pytest.approx(2.5), "LP1"),
        (ids["right"], "superimposed_dead", pytest.approx(1.5), "LP1"),
        (ids["right"], "imposed", pytest.approx(2.5), "LP1"),
    ]
    assert listed["presets"][0]["used_by"] == [ids["left"], ids["right"]]
    assert [i["value_text"] for i in listed["presets"][0]["items"]] == ["1.50", "2.50"]
    # editing the preset leaves the copied loads as they were (copy on apply)
    changed = [office[0], {"load_type": "imposed", "value_kN_per_m2": 3.0}]
    command(client, {"type": "edit_preset", "id": "LP1", "items": changed})
    assert {
        round(x["value"], 6) for x in loads(client)["loads"] if x["load_type"] == "imposed"
    } == {2.5}
    # reapply: the dry run lists the slabs and changes nothing
    before = current(client)
    preview = command(client, {"type": "reapply_preset", "id": "LP1", "dry_run": True})
    assert preview["preset_preview"] == {
        "preset_id": "LP1",
        "slabs": [ids["left"], ids["right"]],
        "removed": ["L1", "L2", "L3", "L4"],
        "added": 4,
    }
    assert current(client) == before
    response = command(client, {"type": "reapply_preset", "id": "LP1"})
    assert response["history"]["undo_label"] == "Reapply Office floor to 2 slabs"
    assert {
        round(x["value"], 6) for x in loads(client)["loads"] if x["load_type"] == "imposed"
    } == {3.0}
    call(client, "POST", "undo")  # one step puts the old values back
    assert {
        round(x["value"], 6) for x in loads(client)["loads"] if x["load_type"] == "imposed"
    } == {2.5}
    call(client, "POST", "redo")
    command(client, {"type": "delete_preset", "id": "LP1"})
    after = loads(client)
    assert after["presets"] == []
    assert len(after["loads"]) == 4 and {x["preset_id"] for x in after["loads"]} == {None}
    refused(client, {"type": "reapply_preset", "id": "LP1"}, 404, "unknown load preset LP1")


def test_preset_with_an_unticked_type_is_refused(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    roof = [{"load_type": "roof_imposed", "value_kN_per_m2": 0.75}]
    command(client, {"type": "add_preset", "name": "Roof", "items": roof})
    refused(
        client,
        {"type": "apply_preset", "id": "LP1", "slab_ids": [ids["left"]]},
        422,
        "Roof imposed is not selected",
    )
    refused(
        client,
        {
            "type": "add_preset",
            "name": "Wind",
            "items": [{"load_type": "wind", "value_kN_per_m2": 1}],
        },
        422,
        "wind is calculated",
    )


def test_loads_save_and_reopen(setup: tuple[TestClient, dict[str, str]], tmp_path: Path) -> None:
    client, ids = setup
    command(client, {"type": "set_load_types", "selected": ["imposed", "superimposed_dead"]})
    command(
        client,
        {
            "type": "add_preset",
            "name": "Office",
            "items": [{"load_type": "imposed", "value_kN_per_m2": 2.5}],
        },
    )
    command(client, {"type": "apply_preset", "id": "LP1", "slab_ids": [ids["left"]]})
    wall = {"mode": "unit_weight", "height": 3000, "thickness_mm": 225, "unit_weight_kN_per_m3": 20}
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_mid"]],
            "load_type": "superimposed_dead",
            "wall": wall,
        },
    )
    command(
        client,
        {
            "type": "add_point_load",
            "target_id": ids["C1"],
            "load_type": "imposed",
            "value_kN": 12,
            "storey_id": "S1",
        },
    )
    before = loads(client)
    call(client, "POST", "project/save")
    call(client, "POST", "project/close")
    opened = post(client, "open", {"path": str(tmp_path / "job.mtsd")})
    assert opened.status_code == 200, opened.text
    assert loads(client) == before


def test_needs_a_project_and_the_token() -> None:
    client = TestClient(create_app(TOKEN))
    assert client.get(f"{URL}/project/loads", headers=HEADERS).status_code == 409
    assert client.get(f"{URL}/project/loads").status_code == 401


def test_loads_plan_texts_and_points(setup: tuple[TestClient, dict[str, str]]) -> None:
    client, ids = setup
    command(client, {"type": "set_load_types", "selected": ["imposed", "superimposed_dead"]})
    left = ids["left"]
    for load_type, value in (("dead", 1.0), ("superimposed_dead", 1.5), ("imposed", 2.0)):
        command(
            client,
            {
                "type": "add_area_loads",
                "slab_ids": [left],
                "load_type": load_type,
                "value_kN_per_m2": value,
            },
        )
    wall = {"mode": "unit_weight", "height": 3000, "thickness_mm": 225, "unit_weight_kN_per_m3": 20}
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_mid"]],
            "load_type": "superimposed_dead",
            "wall": wall,
        },
    )
    command(
        client,
        {
            "type": "add_line_loads",
            "target_ids": [ids["B_mid"]],
            "load_type": "imposed",
            "value_kN_per_m": 5,
        },
    )
    command(
        client,
        {
            "type": "add_point_load",
            "target_id": ids["B_bottom_left"],
            "load_type": "imposed",
            "value_kN": 25,
            "position": 2000,
        },
    )
    command(
        client,
        {
            "type": "add_point_load",
            "target_id": ids["C2"],
            "load_type": "dead",
            "value_kN": 40,
            "storey_id": "S2",
        },
    )
    plan = loads(client)["plan"]
    slabs = {s["slab_id"]: s for s in plan["slabs"]}
    # G = dead 1.00 + superimposed dead 1.50 = 2.50; Q = imposed 2.00
    assert slabs[left]["texts"] == {
        "all": "G 2.50 · Q 2.00 kN/m²",
        "dead": "Gk 1.00 kN/m²",
        "superimposed_dead": "SDL 1.50 kN/m²",
        "imposed": "Qk 2.00 kN/m²",
        "roof_imposed": None,
    }
    assert (slabs[left]["has_imposed"], slabs[left]["label_point"]) == (
        True,
        {"x_mm": 3000.0, "y_mm": 2250.0},
    )
    right = slabs[ids["right"]]
    assert (right["has_imposed"], right["texts"]["all"]) == (False, None)  # no imposed: hatched
    (beam,) = plan["beams"]
    # 3.0 × 0.225 × 20 = 13.5 kN/m superimposed dead; 5.0 kN/m imposed
    assert beam == {
        "beam_id": ids["B_mid"],
        "storey_id": "S1",
        "start": {"x_mm": 6000.0, "y_mm": 0.0},
        "end": {"x_mm": 6000.0, "y_mm": 4500.0},
        "text_angle_deg": 90.0,
        "texts": {
            "all": "G 13.5 · Q 5.0 kN/m",
            "dead": None,
            "superimposed_dead": "SDL 13.5 kN/m",
            "imposed": "Qk 5.0 kN/m",
            "roof_imposed": None,
        },
    }
    assert [
        (p["target_id"], p["storey_id"], p["load_type"], p["at"], p["text"]) for p in plan["points"]
    ] == [
        (ids["B_bottom_left"], "S1", "imposed", {"x_mm": 2000.0, "y_mm": 0.0}, "25.0 kN"),
        (ids["C2"], "S2", "dead", {"x_mm": 6000.0, "y_mm": 0.0}, "40.0 kN"),
    ]
