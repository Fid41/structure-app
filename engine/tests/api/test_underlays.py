"""DXF underlays through the API (spec 11 step 2): inspect, import onto storeys, the view's
transform worked by hand, placement edits undoable, layers and opacity as view settings,
storey deletion, save / copy / reopen with the geometry, never touching the design."""

import hashlib
import json
import math
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io import underlay_inspect
from engine.io.migrations import LATEST_SCHEMA_VERSION, schema_version
from engine.io.project_store import create_project
from engine.model.settings import ProjectSettings

from .test_commands import call, open_with_grid, project_of
from .test_project import HEADERS, TOKEN, full_file, post
from .underlay_samples import plan_dxf_text, write_plan_dxf

COS30 = math.cos(math.radians(30))
# Layer order in the stored geometry (sorted names): 0, A-DOOR, A-WALL, Defpoints, Hidden.
A_WALL, A_DOOR, HIDDEN = 2, 1, 4


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")  # grid A/B × 1/2 (6000 × 4500), S1, S2
    return client


@pytest.fixture
def dxf(tmp_path: Path) -> Path:
    folder = tmp_path / "drawings"
    folder.mkdir()
    return write_plan_dxf(folder / "plan.dxf")


def inspect(client: TestClient, path: Path, units: str | None = None, status: int = 200) -> Any:
    """Inspect through the job API and wait for it: the inspection (status 200), or the
    refusal of the start request (any other status)."""
    body: dict[str, Any] = {"path": str(path)}
    if units is not None:
        body["units"] = units
    if status != 200:
        return call(client, "POST", "project/underlays/inspect", body, status)
    job = finished_job(client, call(client, "POST", "project/underlays/inspect", body, 202))
    assert job["state"] == "done", job
    return job["inspection"]


def finished_job(client: TestClient, job: Any, timeout_s: float = 30) -> Any:
    """Poll an inspect job until it is no longer running."""
    end = time.monotonic() + timeout_s
    while job["state"] == "running":
        assert time.monotonic() < end, job
        time.sleep(0.01)
        job = call(client, "GET", f"project/underlays/inspect/{job['job_id']}")
    return job


def import_body(inspection_id: str, **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "inspection_id": inspection_id,
        "storey_ids": ["S1", "S2"],
        "base_point": {"x_mm": 1000, "y_mm": 500},
        "target": {"x_mm": 0, "y_mm": 0},  # intersection A/1
        "rotation_deg": 30,
    }
    return body | changes


def imported(client: TestClient, dxf: Path, **changes: Any) -> Any:
    inspection = inspect(client, dxf)
    return call(
        client, "POST", "project/underlays", import_body(inspection["inspection_id"], **changes)
    )


def geometry(client: TestClient, route: str) -> bytes:
    response = client.get(f"/api/v1/project/underlays/{route}/geometry", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    return response.content


# --- inspect -------------------------------------------------------------------------


def test_inspect_reports_units_layers_and_hash(client: TestClient, dxf: Path) -> None:
    result = inspect(client, dxf)
    assert result["inspection_id"] == "I1"
    assert result["file_name"] == "plan.dxf" and result["source_path"] == str(dxf)
    assert result["sha256"] == hashlib.sha256(dxf.read_bytes()).hexdigest()
    assert (result["units"], result["units_from_file"]) == ("mm", True)
    assert [(x["name"], x["entity_count"], x["visible_in_file"]) for x in result["layers"]] == [
        ("0", 0, True),
        ("A-DOOR", 1, True),
        ("A-WALL", 2, True),
        ("Defpoints", 0, True),
        ("Hidden", 1, False),
    ]
    assert result["extent"] == {"min_x_mm": 0, "min_y_mm": 0, "max_x_mm": 12000, "max_y_mm": 9000}
    assert result["entity_count"] == 4 and result["warnings"] == [] and result["skipped"] == []
    assert result["geometry_bytes"] > 0 and result["geometry_text"].endswith(" MB")


def test_inspecting_the_same_file_again_reuses_the_parse(client: TestClient, dxf: Path) -> None:
    assert inspect(client, dxf)["inspection_id"] == "I1"
    assert inspect(client, dxf)["inspection_id"] == "I1"
    assert inspect(client, dxf, "m")["inspection_id"] == "I2"  # other units: parsed again


def test_file_without_units_asks_for_them(client: TestClient, tmp_path: Path) -> None:
    path = write_plan_dxf(tmp_path / "nounits.dxf", insunits=None)
    asked = finished_job(
        client, call(client, "POST", "project/underlays/inspect", {"path": str(path)}, 202)
    )
    assert (asked["state"], asked["inspection"], asked["can_change_units"]) == (
        "needs_units",
        None,
        True,
    )
    started = call(
        client, "POST", f"project/underlays/inspect/{asked['job_id']}/units", {"units": "m"}
    )
    assert (started["state"], started["phase"]) == ("running", "processing")
    in_m = finished_job(client, started)["inspection"]
    assert in_m["units"] == "m" and not in_m["units_from_file"]
    assert in_m["extent"]["max_x_mm"] == 12_000_000
    assert in_m["units_warning"] == (
        "Drawing is 12000 m wide — are the units right? It looks like mm: choose mm as the"
        " drawing units."
    )
    assert in_m["warnings"] == []  # the units warning has its own field
    changed = call(
        client, "POST", f"project/underlays/inspect/{asked['job_id']}/units", {"units": "mm"}
    )
    in_mm = finished_job(client, changed)["inspection"]
    assert in_mm["units_warning"] is None and in_mm["extent"]["max_x_mm"] == 12000
    assert in_mm["inspection_id"] != in_m["inspection_id"]
    call(client, "POST", f"project/underlays/inspect/{asked['job_id']}/cancel")
    refused = call(
        client, "POST", f"project/underlays/inspect/{asked['job_id']}/units", {"units": "m"}, 422
    )
    assert refused["detail"] == "nounits.dxf is no longer held in memory; inspect the file again"
    call(client, "POST", "project/underlays/inspect/J9/units", {"units": "m"}, 404)


def test_geometry_vertex_as_base_point_equals_mm(client: TestClient, dxf: Path) -> None:
    """The dialog sends the snapped vertex in stored units; the engine converts it."""
    inspection_id = inspect(client, dxf)["inspection_id"]
    vertex = {"geometry_x": 10000, "geometry_y": 5000}  # (1000, 500) mm at 0.1 mm per unit
    by_vertex = project_of(
        call(
            client,
            "POST",
            "project/underlays",
            import_body(inspection_id, storey_ids=["S1"], base_point=vertex),
        )
    )
    (u1,) = by_vertex.underlays
    assert (u1.base_x_mm, u1.base_y_mm) == (1000, 500)
    edited = project_of(
        call(
            client,
            "PUT",
            "project/underlays/U1",
            {"base_point": {"geometry_x": 25, "geometry_y": -5}},
        )
    )
    assert (edited.underlays[0].base_x_mm, edited.underlays[0].base_y_mm) == (2.5, -0.5)


def test_import_lets_the_held_drawing_go(client: TestClient, dxf: Path) -> None:
    job = finished_job(
        client, call(client, "POST", "project/underlays/inspect", {"path": str(dxf)}, 202)
    )
    assert job["can_change_units"]
    call(client, "POST", "project/underlays", import_body(job["inspection"]["inspection_id"]))
    after = call(client, "GET", f"project/underlays/inspect/{job['job_id']}")
    assert (after["state"], after["can_change_units"]) == ("done", False)


def test_preview_transform_is_the_geometry_scale(client: TestClient, dxf: Path) -> None:
    result = inspect(client, dxf)
    assert result["preview_transform"] == {
        "a": 0.1,
        "b": 0.0,
        "c": 0.0,
        "d": 0.1,
        "e": 0.0,
        "f": 0.0,
    }
    assert result["memory_text"] is not None and result["memory_text"].endswith(" GB")


def test_inspect_errors(client: TestClient, tmp_path: Path) -> None:
    dwg = tmp_path / "plan.dwg"
    dwg.write_bytes(b"AC1032" + b"\0" * 64)
    assert inspect(client, dwg, status=422)["detail"] == (
        "plan.dwg is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD"
    )
    assert inspect(client, tmp_path / "gone.dxf", status=422)["detail"] == "gone.dxf was not found"
    assert inspect(client, Path("plan.dxf"), status=422)["detail"] == "path must be absolute"
    bad = call(client, "POST", "project/underlays/inspect", {"path": str(dwg), "units": "ft"}, 422)
    assert "units" in json.dumps(bad)


def test_large_geometry_warns(dxf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The warning is worked out where the parse runs (the child process), so the threshold
    is patched for `parse_for_import` itself; the job passes its warnings through."""
    monkeypatch.setattr(underlay_inspect, "LARGE_GEOMETRY_bytes", 10)
    parsed = underlay_inspect.parse_for_import(dxf, None)
    size_mb = len(parsed.geometry) / 1e6
    assert list(parsed.warnings) == [
        f"The underlay geometry is {size_mb:.1f} MB compressed (more than 0 MB): the project"
        " file and every autosave get bigger; hide or purge unneeded layers in the DXF if you can"
    ]


def test_inspection_geometry(client: TestClient, dxf: Path) -> None:
    inspection_id = inspect(client, dxf)["inspection_id"]
    data = json.loads(geometry(client, f"inspections/{inspection_id}"))
    assert data == {
        "format": 1,
        "scale_mm": 0.1,
        "layers": ["0", "A-DOOR", "A-WALL", "Defpoints", "Hidden"],
        "polylines": [
            [A_WALL, 1, 0, 0, 120000, 0, 120000, 90000, 0, 90000],
            [A_DOOR, 0, 10000, 0, 10000, 9000],
            [HIDDEN, 0, 0, 45000, 120000, 45000],
        ],
        "texts": [[A_WALL, 20000, 30000, 2500, 0.0, "LIVING"]],
        "centres": [],  # step 3b: the outline is 12 m across, over the 1200 mm limit
    }
    missing = client.get("/api/v1/project/underlays/inspections/I9/geometry", headers=HEADERS)
    assert missing.status_code == 404


# --- import and the view ---------------------------------------------------------------


def test_import_onto_two_storeys_shares_one_drawing(client: TestClient, dxf: Path) -> None:
    response = imported(client, dxf)
    assert response["history"]["undo_label"] == "Import underlay plan.dxf to Ground, First"
    project = project_of(response)
    (drawing,) = project.underlay_drawings
    assert drawing.id == "D1" and drawing.source_path == str(dxf)
    assert drawing.sha256 == hashlib.sha256(dxf.read_bytes()).hexdigest()
    assert [(u.id, u.storey_id, u.drawing_id, u.target_node) for u in project.underlays] == [
        ("U1", "S1", "D1", "N1"),
        ("U2", "S2", "D1", "N1"),
    ]
    assert [(r.grid_id, r.label) for r in project.nodes[0].grid_lines] == [("G1", "A"), ("G1", "1")]
    # default view: the layer off in the file is hidden, opacity 40 %
    assert [
        (v.placement_id, v.hidden_layers, v.opacity_percent) for v in project.view.underlays
    ] == [
        ("U1", ("Hidden",), 40),
        ("U2", ("Hidden",), 40),
    ]


def test_view_transform_and_extent_by_hand(client: TestClient, dxf: Path) -> None:
    """base (1000, 500) on A/1 (0, 0), turned 30°: world = R(30°) (p - base)."""
    u1 = imported(client, dxf)["view"]["underlays"][0]
    assert u1["target_label"] == "A/1" and u1["rotation_text"] == "30.000°"
    assert u1["base_point"] == {"x_mm": 1000, "y_mm": 500}
    assert u1["target_point"] == {"x_mm": 0, "y_mm": 0}
    t = u1["transform"]
    # a = 0.1 cos 30°, b = 0.1 sin 30°; e = -(cos 30° · 1000 - sin 30° · 500) = -616.025,
    # f = -(sin 30° · 1000 + cos 30° · 500) = -933.013
    assert t["a"] == pytest.approx(0.1 * COS30) and t["b"] == pytest.approx(0.05)
    assert t["c"] == pytest.approx(-0.05) and t["d"] == pytest.approx(0.1 * COS30)
    assert t["e"] == pytest.approx(-616.0254, abs=1e-4)
    assert t["f"] == pytest.approx(-933.0127, abs=1e-4)
    # stored (20000, 5000) = drawing (2000, 500): 1000 mm right of the base → (866.025, 500)
    x = t["a"] * 20000 + t["c"] * 5000 + t["e"]
    y = t["b"] * 20000 + t["d"] * 5000 + t["f"]
    assert (x, y) == (pytest.approx(866.0254, abs=1e-4), pytest.approx(500, abs=1e-9))
    # corners of 12 000 × 9 000 turned: (0,9000) → (-5116.025, 6861.216),
    # (12000,0) → (9776.279, 5066.987), (0,0) → (-616.025, -933.013), (12000,9000) → y 12861.216
    assert u1["extent"] == {
        "min_x_mm": -5116.025,
        "min_y_mm": -933.013,
        "max_x_mm": 9776.279,
        "max_y_mm": 12861.216,
    }
    assert [(x["name"], x["shown"]) for x in u1["layers"]] == [
        ("0", True),
        ("A-DOOR", True),
        ("A-WALL", True),
        ("Defpoints", True),
        ("Hidden", False),
    ]
    assert u1["opacity_percent"] == 40
    assert (u1["storey_name"], u1["file_name"], u1["units"]) == ("Ground", "plan.dxf", "mm")


def test_drawing_geometry_equals_the_inspected_one(client: TestClient, dxf: Path) -> None:
    inspection_id = inspect(client, dxf)["inspection_id"]
    call(client, "POST", "project/underlays", import_body(inspection_id))
    assert geometry(client, "drawings/D1") == geometry(client, f"inspections/{inspection_id}")
    missing = client.get("/api/v1/project/underlays/drawings/D9/geometry", headers=HEADERS)
    assert missing.status_code == 404


def test_hidden_layers_given_at_import(client: TestClient, dxf: Path) -> None:
    response = imported(client, dxf, storey_ids=["S1"], hidden_layers=["A-DOOR"])
    assert project_of(response).view.underlays[0].hidden_layers == ("A-DOOR",)
    inspection_id = inspect(client, dxf)["inspection_id"]
    body = import_body(inspection_id, storey_ids=["S2"], hidden_layers=["Nope"])
    assert call(client, "POST", "project/underlays", body, 422)["detail"] == "unknown layer Nope"


def test_opacity_given_at_import_is_a_view_setting(client: TestClient, dxf: Path) -> None:
    # Two storeys at 65 %; not given → the default 40 % (spec 11 step 2b-2b, founder).
    response = imported(client, dxf, storey_ids=["S1", "S2"], opacity_percent=65)
    project = project_of(response)
    assert [v.opacity_percent for v in project.view.underlays] == [65, 65]
    assert [u["opacity_percent"] for u in response["view"]["underlays"]] == [65, 65]
    # Not in undo: undo removes the import, redo brings back the placements with 65 %.
    call(client, "POST", "undo")
    redone = project_of(call(client, "POST", "redo"))
    assert [v.opacity_percent for v in redone.view.underlays] == [65, 65]
    replaced = imported(client, dxf, storey_ids=["S1"], replace=True)
    assert project_of(replaced).view.underlays[-1].opacity_percent == 40
    inspection_id = inspect(client, dxf)["inspection_id"]
    for bad in (-1, 101, 40.5):
        body = import_body(inspection_id, storey_ids=["S2"], replace=True, opacity_percent=bad)
        call(client, "POST", "project/underlays", body, 422)


def test_second_underlay_on_a_storey_needs_replace(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    inspection_id = inspect(client, dxf)["inspection_id"]
    body = import_body(inspection_id, storey_ids=["S2"])
    refused = call(client, "POST", "project/underlays", body, 422)
    assert refused["detail"] == (
        "First already has an underlay (plan.dxf); replace it to import another"
    )
    replaced = call(client, "POST", "project/underlays", body | {"replace": True})
    project = project_of(replaced)
    # drawing ids are never reused in a session: the new drawing is D2
    assert [(u.id, u.storey_id, u.drawing_id) for u in project.underlays] == [
        ("U1", "S1", "D1"),
        ("U2", "S2", "D2"),
    ]
    assert [d.id for d in project.underlay_drawings] == ["D1", "D2"]


def test_import_refusals_change_nothing(client: TestClient, dxf: Path) -> None:
    before = call(client, "GET", "project/current")["project"]
    inspection_id = inspect(client, dxf)["inspection_id"]
    for body, status, detail in (
        (import_body("I9"), 422, "inspection I9 is no longer held; inspect the file again"),
        (import_body(inspection_id, storey_ids=["S9"]), 404, "no storey S9"),
        (
            import_body(inspection_id, storey_ids=["S1", "S1"]),
            422,
            "a storey is listed more than once",
        ),
        (import_body(inspection_id, target={"node": "N9"}), 404, "no node N9"),
    ):
        assert call(client, "POST", "project/underlays", body, status)["detail"] == detail
    assert call(client, "POST", "project/underlays", import_body(inspection_id, storey_ids=[]), 422)
    assert call(client, "GET", "project/current")["project"] == before


def test_undo_and_redo_import(client: TestClient, dxf: Path) -> None:
    done = imported(client, dxf)
    stored = geometry(client, "drawings/D1")
    undone = call(client, "POST", "undo")
    assert project_of(undone).underlays == () and project_of(undone).nodes == ()
    assert project_of(undone).view.underlays == ()
    assert (
        client.get("/api/v1/project/underlays/drawings/D1/geometry", headers=HEADERS).status_code
        == 404
    )
    redone = call(client, "POST", "redo")
    assert project_of(redone).underlays == project_of(done).underlays
    assert geometry(client, "drawings/D1") == stored
    assert redone["view"]["underlays"][0]["opacity_percent"] == 40  # the import's default


def test_undo_then_redo_gives_back_hidden_layers_and_opacity(client: TestClient, dxf: Path) -> None:
    """Views are not in undo, but the session remembers them by storey + drawing (2a-2)."""
    imported(client, dxf)
    call(client, "POST", "project/underlays/U1/view", {"hidden_layers": ["A-DOOR"]})
    viewed = call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 70})
    views = project_of(viewed).view.underlays
    assert project_of(call(client, "POST", "undo")).view.underlays == ()
    redone = project_of(call(client, "POST", "redo"))
    assert sorted(redone.view.underlays, key=lambda v: v.placement_id) == sorted(
        views, key=lambda v: v.placement_id
    )
    u1 = next(v for v in redone.view.underlays if v.placement_id == "U1")
    assert (u1.hidden_layers, u1.opacity_percent) == (("A-DOOR",), 70)


def test_undoing_a_storey_deletion_gives_back_its_underlay_view(
    client: TestClient, dxf: Path
) -> None:
    imported(client, dxf)
    call(client, "POST", "project/underlays/U2/view", {"hidden_layers": [], "opacity_percent": 15})
    call(client, "DELETE", "project/storeys/S2")
    back = project_of(call(client, "POST", "undo"))
    u2 = next(v for v in back.view.underlays if v.placement_id == "U2")
    assert (u2.hidden_layers, u2.opacity_percent) == ((), 15)


def test_undoing_a_replace_gives_back_the_old_view(client: TestClient, dxf: Path) -> None:
    imported(client, dxf, storey_ids=["S1"])
    call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 25})
    inspection_id = inspect(client, dxf)["inspection_id"]
    body = import_body(inspection_id, storey_ids=["S1"], replace=True)
    replaced = project_of(call(client, "POST", "project/underlays", body))
    assert [
        (u.drawing_id, v.opacity_percent)
        for u, v in zip(replaced.underlays, replaced.view.underlays, strict=True)
    ] == [("D2", 40)]
    back = project_of(call(client, "POST", "undo"))
    assert [
        (u.drawing_id, v.opacity_percent)
        for u, v in zip(back.underlays, back.view.underlays, strict=True)
    ] == [("D1", 25)]


def test_view_memory_ends_with_the_session(client: TestClient, dxf: Path, tmp_path: Path) -> None:
    """After reopening, the views saved in the file apply; undo history is empty anyway."""
    imported(client, dxf)
    call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 55})
    assert post(client, "close").status_code == 200
    reopened = project_of(post(client, "open", {"path": str(tmp_path / "job.mtsd")}).json())
    by_id = {v.placement_id: v.opacity_percent for v in reopened.view.underlays}
    assert by_id == {"U1": 55, "U2": 40}


# --- edits -----------------------------------------------------------------------------


def test_edit_rotation_base_and_target_is_undoable(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    turned = call(client, "PUT", "project/underlays/U1", {"rotation_deg": 270})
    assert turned["history"]["undo_label"] == "Edit underlay U1 (Ground)"
    assert project_of(turned).underlays[0].rotation_deg == -90  # normalised to (-180, 180]
    moved = call(
        client,
        "PUT",
        "project/underlays/U2",
        {"base_point": {"x_mm": 0, "y_mm": 0}, "target": {"x_mm": 6000, "y_mm": 4500}},
    )
    project = project_of(moved)
    u2 = project.underlays[1]
    assert (u2.base_x_mm, u2.base_y_mm, u2.target_node) == (0, 0, "N2")
    assert moved["view"]["underlays"][1]["target_label"] == "B/2"
    assert [n.id for n in project.nodes] == ["N1", "N2"]  # N1 still holds U1
    undone = call(client, "POST", "undo")
    assert project_of(undone).underlays[1].target_node == "N1"
    assert [n.id for n in project_of(undone).nodes] == ["N1"]  # unused N2 gone


def test_edit_refusals(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    assert call(client, "PUT", "project/underlays/U9", {"rotation_deg": 5}, 404)["detail"] == (
        "no underlay U9"
    )
    assert call(client, "PUT", "project/underlays/U1", {}, 422)
    assert call(client, "DELETE", "project/underlays/U9", None, 404)["detail"] == "no underlay U9"


def test_layers_and_opacity_are_view_settings(client: TestClient, dxf: Path) -> None:
    done = imported(client, dxf)
    label = done["history"]["undo_label"]
    hidden = call(
        client, "POST", "project/underlays/U1/view", {"hidden_layers": ["A-DOOR", "Hidden"]}
    )
    assert hidden["history"]["undo_label"] == label  # not recorded in undo
    assert [x["shown"] for x in hidden["view"]["underlays"][0]["layers"]] == [
        True,
        False,
        True,
        True,
        False,
    ]
    faded = call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 70})
    u1 = faded["view"]["underlays"][0]
    assert u1["opacity_percent"] == 70
    assert [x["name"] for x in u1["layers"] if not x["shown"]] == ["A-DOOR", "Hidden"]  # kept
    assert faded["view"]["underlays"][1]["opacity_percent"] == 40  # U2 untouched
    assert faded["history"]["undo_label"] == label
    for body, status in (
        ({"hidden_layers": ["Nope"]}, 422),
        ({"opacity_percent": 101}, 422),
        ({}, 422),
    ):
        call(client, "POST", "project/underlays/U1/view", body, status)
    call(client, "POST", "project/underlays/U9/view", {"opacity_percent": 10}, 404)
    # undoing the import forgets the views of its underlays
    assert project_of(call(client, "POST", "undo")).view.underlays == ()


def test_view_changes_mark_nothing_and_are_saved(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    imported(client, dxf)
    call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 15})
    assert post(client, "close").status_code == 200
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    view = call(client, "GET", "project/grids-storeys")["view"]
    assert view["underlays"][0]["opacity_percent"] == 15


def test_remove_underlay(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    one = call(client, "DELETE", "project/underlays/U2")
    assert one["history"]["undo_label"] == "Remove underlay U2 (First)"
    assert [d.id for d in project_of(one).underlay_drawings] == ["D1"]  # U1 still uses it
    last = project_of(call(client, "DELETE", "project/underlays/U1"))
    assert last.underlays == () and last.underlay_drawings == () and last.nodes == ()
    back = project_of(call(client, "POST", "undo"))
    assert [u.id for u in back.underlays] == ["U1"] and [d.id for d in back.underlay_drawings] == [
        "D1"
    ]
    assert geometry(client, "drawings/D1")


def test_deleting_a_storey_removes_its_underlay_in_one_undo(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    deleted = call(client, "DELETE", "project/storeys/S2")
    assert deleted["history"]["undo_label"] == "Delete storey S2"
    project = project_of(deleted)
    assert [u.id for u in project.underlays] == ["U1"]
    assert [v.placement_id for v in project.view.underlays] == ["U1"]
    undone = project_of(call(client, "POST", "undo"))
    assert [s.id for s in undone.storeys] == ["S1", "S2"]
    assert [(u.id, u.storey_id) for u in undone.underlays] == [("U1", "S1"), ("U2", "S2")]


def test_target_follows_a_grid_edit(client: TestClient, dxf: Path) -> None:
    imported(client, dxf, target={"x_mm": 6000, "y_mm": 4500})  # B/2
    grid = {
        "lines": [
            {"label": "A", "axis": "x", "offset": 0},
            {"label": "B", "axis": "x", "offset": 7000},
            {"label": "1", "axis": "y", "offset": 0},
            {"label": "2", "axis": "y", "offset": 4500},
        ]
    }
    edited = call(client, "PUT", "project/grids/G1", grid)
    assert edited["view"]["underlays"][0]["target_point"] == {"x_mm": 7000, "y_mm": 4500}
    assert edited["view"]["underlays"][0]["target_label"] == "B/2"
    undone = call(client, "POST", "undo")
    assert undone["view"]["underlays"][0]["target_point"] == {"x_mm": 6000, "y_mm": 4500}


# --- files -----------------------------------------------------------------------------


def test_save_close_open_restores_underlays_and_geometry(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    done = project_of(imported(client, dxf))
    stored = geometry(client, "drawings/D1")
    assert post(client, "close").status_code == 200
    reopened = post(client, "open", {"path": str(tmp_path / "job.mtsd")}).json()
    project = project_of(reopened)
    assert project.underlay_drawings == done.underlay_drawings
    assert project.underlays == done.underlays and project.view == done.view
    assert geometry(client, "drawings/D1") == stored


def test_copied_file_alone_holds_the_underlay(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    imported(client, dxf)
    stored = geometry(client, "drawings/D1")
    assert post(client, "close").status_code == 200
    other = tmp_path / "elsewhere"
    other.mkdir()
    shutil.copy(tmp_path / "job.mtsd", other / "copy.mtsd")
    dxf.unlink()  # the source DXF is not needed
    assert post(client, "open", {"path": str(other / "copy.mtsd")}).status_code == 200
    assert geometry(client, "drawings/D1") == stored


def test_version_1_file_opens_and_is_saved_as_the_latest_version(tmp_path: Path, dxf: Path) -> None:
    path = tmp_path / "old.mtsd"
    create_project(path, ProjectSettings())
    conn = sqlite3.connect(path, isolation_level=None)
    try:  # as a version 1 file (before underlays) looks
        conn.execute("DROP TABLE underlay_drawings")
        conn.execute("DROP TABLE underlays")
        conn.execute("DROP TABLE traces")  # schema 3 (spec 17 step 2b)
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
    finally:
        conn.close()
    client = TestClient(create_app(TOKEN))
    opened = post(client, "open", {"path": str(path)})
    assert opened.status_code == 200 and project_of(opened.json()).underlays == ()
    assert post(client, "close").status_code == 200
    conn = sqlite3.connect(path)
    try:
        assert schema_version(conn) == LATEST_SCHEMA_VERSION == 3
    finally:
        conn.close()


def test_import_marks_nothing_out_of_date(tmp_path: Path, dxf: Path) -> None:
    path, saved = full_file(tmp_path)
    client = TestClient(create_app(TOKEN))
    assert post(client, "open", {"path": str(path)}).status_code == 200
    inspection_id = inspect(client, dxf)["inspection_id"]
    storey = saved.storeys[0].id
    body = import_body(inspection_id, storey_ids=[storey], target={"x_mm": 123, "y_mm": 456})
    project = project_of(call(client, "POST", "project/underlays", body))
    assert project.results == saved.results and project.settings == saved.settings
    assert project.elements == saved.elements and project.loads == saved.loads
    assert any(r.status != "not_designed" for r in project.results)


def test_routes_need_a_project_and_the_token(tmp_path: Path, dxf: Path) -> None:
    client = TestClient(create_app(TOKEN))
    assert call(client, "POST", "project/underlays/inspect", {"path": str(dxf)}, 409)
    for method, route in (
        ("POST", "project/underlays/inspect"),
        ("GET", "project/underlays/inspections/I1/geometry"),
        ("GET", "project/underlays/drawings/D1/geometry"),
        ("POST", "project/underlays"),
        ("PUT", "project/underlays/U1"),
        ("POST", "project/underlays/U1/view"),
        ("DELETE", "project/underlays/U1"),
    ):
        assert client.request(method, f"/api/v1/{route}").status_code == 401


def test_routes_are_in_the_openapi_schema() -> None:
    client = TestClient(create_app(TOKEN))
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    for route in (
        "/api/v1/project/underlays/inspect",
        "/api/v1/project/underlays",
        "/api/v1/project/underlays/{underlay_id}",
        "/api/v1/project/underlays/{underlay_id}/view",
        "/api/v1/project/underlays/drawings/{drawing_id}/geometry",
    ):
        assert route in paths
    geometry_schema = paths["/api/v1/project/underlays/drawings/{drawing_id}/geometry"]["get"]
    content = geometry_schema["responses"]["200"]["content"]["application/json"]["schema"]
    assert content == {"$ref": "#/components/schemas/UnderlayGeometryOut"}


def test_undoing_a_replace_by_a_drawing_with_other_layers(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    """Regression (2a-2): the replacement reuses the id U1; undo must not keep its view,
    whose hidden layer does not exist in the old drawing."""
    imported(client, dxf, storey_ids=["S1"])
    call(client, "POST", "project/underlays/U1/view", {"hidden_layers": ["A-DOOR"]})
    other = tmp_path / "drawings" / "other.dxf"
    other.write_text(
        plan_dxf_text().replace("A-DOOR", "OTHER-LAYER"), encoding="ascii", newline="\n"
    )
    inspection_id = inspect(client, other)["inspection_id"]
    body = import_body(inspection_id, storey_ids=["S1"], replace=True)
    call(client, "POST", "project/underlays", body)
    call(client, "POST", "project/underlays/U1/view", {"hidden_layers": ["OTHER-LAYER"]})
    back = project_of(call(client, "POST", "undo"))
    assert [
        (u.drawing_id, v.hidden_layers)
        for u, v in zip(back.underlays, back.view.underlays, strict=True)
    ] == [("D1", ("A-DOOR",))]
    again = project_of(call(client, "POST", "redo"))
    assert [
        (u.drawing_id, v.hidden_layers)
        for u, v in zip(again.underlays, again.view.underlays, strict=True)
    ] == [("D2", ("OTHER-LAYER",))]
