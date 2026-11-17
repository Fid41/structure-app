"""/api/v1/project grids and storeys (spec 09 step 1): CRUD, m → mm, stacked levels."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.project_store import save_project
from engine.model.project import Project
from engine.model.settings import ProjectSettings

from .test_project import HEADERS, TOKEN, full_file, post

URL = "/api/v1/project"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


@pytest.fixture
def opened(client: TestClient, tmp_path: Path) -> Path:
    path = tmp_path / "job.mtsd"
    # These tests enter lengths in m; mm (the default) is covered at the end.
    body = {"path": str(path), "settings": {"length_unit": "m"}}
    assert post(client, "create", body).status_code == 200
    return path


def call(client: TestClient, method: str, route: str, body: Any = None) -> Any:
    return client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)


def project_of(response: Any) -> Project:
    assert response.status_code == 200, response.text
    return Project.model_validate(response.json()["project"])


ORTHOGONAL = {
    "lines": [
        {"label": "A", "axis": "x", "spacing": 0},
        {"label": "B", "axis": "x", "spacing": 6},
        {"label": "C", "axis": "x", "spacing": 4.5},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "offset": 5.25},
    ]
}


def storeys_view(response: Any) -> list[tuple[str, str, float, float]]:
    return [
        (s["id"], s["name"], s["level_m"], s["height"]) for s in response.json()["view"]["storeys"]
    ]


def add_storeys(client: TestClient, *rows: tuple[str, float]) -> Any:
    response = None
    for name, height in rows:
        response = call(client, "POST", "storeys", {"name": name, "height": height})
        assert response.status_code == 200, response.text
    return response


# --- grids -------------------------------------------------------------------------


@pytest.mark.usefixtures("opened")
def test_add_grid_converts_m_to_mm_and_accumulates_spacing(client: TestClient) -> None:
    response = call(client, "POST", "grids", ORTHOGONAL)
    grid = project_of(response).grids[0]
    assert grid.id == "G1"
    assert [(g.label, g.axis, g.offset_mm) for g in grid.lines] == [
        ("A", "x", 0.0),
        ("B", "x", 6000.0),
        ("C", "x", 10500.0),
        ("1", "y", 0.0),
        ("2", "y", 5250.0),
    ]
    lines = response.json()["view"]["grids"][0]["lines"]
    assert [(g["offset"], g["spacing"]) for g in lines] == [
        (0.0, None),
        (6.0, 6.0),
        (10.5, 4.5),
        (0.0, None),
        (5.25, 5.25),
    ]


@pytest.mark.usefixtures("opened")
def test_spacing_and_offset_inputs_give_the_same_grid(client: TestClient) -> None:
    by_offset = {
        "lines": [
            {"label": "A", "axis": "x", "offset": 0},
            {"label": "B", "axis": "x", "offset": 6},
            {"label": "C", "axis": "x", "offset": 10.5},
            {"label": "1", "axis": "y", "spacing": 0},
            {"label": "2", "axis": "y", "spacing": 5.25},
        ]
    }
    first = project_of(call(client, "POST", "grids", ORTHOGONAL)).grids[0]
    second = project_of(call(client, "POST", "grids", by_offset)).grids[1]
    assert second.id == "G2"
    assert second.lines == first.lines


@pytest.mark.usefixtures("opened")
def test_skewed_grid_with_origin(client: TestClient) -> None:
    body = {
        "grid_type": "skewed",
        "origin_x": 12,
        "origin_y": -0.3,
        "angle_deg": 30,
        "lines": [{"label": "X1", "axis": "x", "spacing": 0}],
    }
    response = call(client, "POST", "grids", body)
    grid = project_of(response).grids[0]
    assert (grid.grid_type, grid.origin_x_mm, grid.origin_y_mm, grid.angle_deg) == (
        "skewed",
        12000.0,
        -300.0,
        30.0,
    )
    view = response.json()["view"]["grids"][0]
    assert (view["origin_x"], view["origin_y"], view["angle_deg"]) == (12.0, -0.3, 30.0)


@pytest.mark.usefixtures("opened")
def test_edit_and_delete_grid(client: TestClient) -> None:
    call(client, "POST", "grids", ORTHOGONAL)
    edited = {"lines": [{"label": "A", "axis": "x", "spacing": 0}]}
    assert len(project_of(call(client, "PUT", "grids/G1", edited)).grids[0].lines) == 1
    assert project_of(call(client, "DELETE", "grids/G1")).grids == ()
    # the freed id is reused
    assert project_of(call(client, "POST", "grids", ORTHOGONAL)).grids[0].id == "G1"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {
                "lines": [
                    {"label": "A", "axis": "x", "spacing": 0},
                    {"label": "B", "axis": "x", "spacing": 0},
                ]
            },
            "grid G1: spacing from line A to B is 0 mm; it must be more than 0",
        ),
        (
            {
                "lines": [
                    {"label": "A", "axis": "x", "offset": 6},
                    {"label": "B", "axis": "x", "offset": 2},
                ]
            },
            "spacing from line A to B is -4000 mm",
        ),
        (
            {
                "lines": [
                    {"label": "A", "axis": "x", "offset": 0},
                    {"label": "A", "axis": "y", "offset": 0},
                ]
            },
            "line labels must be unique",
        ),
        ({"grid_type": "skewed", "angle_deg": 0}, "use an orthogonal grid for 0°"),
        ({"angle_deg": 10}, "an orthogonal grid has angle 0"),
        (
            {"lines": [{"label": "A", "axis": "x", "spacing": 1, "offset": 1}]},
            "line A: give either spacing or offset",
        ),
        ({"lines": [{"label": "A", "axis": "x"}]}, "give either spacing or offset"),
    ],
)
@pytest.mark.usefixtures("opened")
def test_bad_grids_are_422_with_the_message_and_change_nothing(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    response = call(client, "POST", "grids", body)
    assert response.status_code == 422
    assert message in str(response.json()["detail"])
    assert project_of(call(client, "GET", "grids-storeys")).grids == ()


@pytest.mark.usefixtures("opened")
def test_bad_grid_edit_keeps_the_old_grid(client: TestClient) -> None:
    before = project_of(call(client, "POST", "grids", ORTHOGONAL)).grids
    bad = {
        "lines": [
            {"label": "A", "axis": "x", "offset": 1},
            {"label": "B", "axis": "x", "offset": 1},
        ]
    }
    assert call(client, "PUT", "grids/G1", bad).status_code == 422
    assert project_of(call(client, "GET", "grids-storeys")).grids == before


@pytest.mark.usefixtures("opened")
def test_unknown_ids_are_404(client: TestClient) -> None:
    for method, route, body in (
        ("PUT", "grids/G9", ORTHOGONAL),
        ("DELETE", "grids/G9", None),
        ("PUT", "storeys/S9", {"name": "x", "height": 3}),
        ("DELETE", "storeys/S9", None),
    ):
        response = call(client, method, route, body)
        assert response.status_code == 404, route
        assert "G9" in response.json()["detail"] or "S9" in response.json()["detail"]


# --- storeys -----------------------------------------------------------------------


@pytest.mark.usefixtures("opened")
def test_storeys_stack_from_the_base_level(client: TestClient) -> None:
    response = add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0), ("Level 2", 3.2))
    assert storeys_view(response) == [
        ("S1", "Ground", 0.0, 3.5),
        ("S2", "Level 1", 3.5, 3.0),
        ("S3", "Level 2", 6.5, 3.2),
    ]
    project = project_of(response)
    assert [s.level_mm for s in project.storeys] == [0.0, 3500.0, 6500.0]
    assert response.json()["view"]["base_level_m"] == 0.0


@pytest.mark.usefixtures("opened")
def test_changing_a_height_moves_every_storey_above(client: TestClient) -> None:
    add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0), ("Level 2", 3.0))
    response = call(client, "PUT", "storeys/S1", {"name": "Ground floor", "height": 4.0})
    assert storeys_view(response) == [
        ("S1", "Ground floor", 0.0, 4.0),
        ("S2", "Level 1", 4.0, 3.0),
        ("S3", "Level 2", 7.0, 3.0),
    ]


@pytest.mark.usefixtures("opened")
def test_reorder_restacks_levels(client: TestClient) -> None:
    add_storeys(client, ("Ground", 4.0), ("Level 1", 3.0), ("Level 2", 3.5))
    response = call(client, "POST", "storeys/order", {"ids": ["S2", "S1", "S3"]})
    assert storeys_view(response) == [
        ("S2", "Level 1", 0.0, 3.0),
        ("S1", "Ground", 3.0, 4.0),
        ("S3", "Level 2", 7.0, 3.5),
    ]


@pytest.mark.parametrize("ids", [["S1", "S2"], ["S1", "S2", "S3", "S3"], ["S1", "S2", "S9"]])
@pytest.mark.usefixtures("opened")
def test_reorder_must_list_every_storey_once(client: TestClient, ids: list[str]) -> None:
    before = storeys_view(add_storeys(client, ("A", 3), ("B", 3), ("C", 3)))
    response = call(client, "POST", "storeys/order", {"ids": ids})
    assert response.status_code == 422
    assert response.json()["detail"] == "ids must list every storey exactly once"
    assert storeys_view(call(client, "GET", "grids-storeys")) == before


@pytest.mark.usefixtures("opened")
def test_base_level_restacks_every_storey(client: TestClient) -> None:
    add_storeys(client, ("Basement", 3.0), ("Ground", 3.5))
    response = call(client, "POST", "storeys/base-level", {"base_level_m": -3.0})
    assert storeys_view(response) == [("S1", "Basement", -3.0, 3.0), ("S2", "Ground", 0.0, 3.5)]
    assert project_of(response).settings.base_level_mm == -3000.0
    assert response.json()["view"]["base_level_m"] == -3.0


@pytest.mark.usefixtures("opened")
def test_base_level_change_through_settings_restacks(client: TestClient) -> None:
    project = project_of(add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0)))
    settings = project.settings.model_copy(update={"base_level_mm": 1200.0})
    response = post(client, "settings", {"settings": settings.model_dump(mode="json")})
    assert response.status_code == 200, response.text
    assert response.json()["marked_out_of_date"] == 0
    levels = [s.level_mm for s in project_of(response).storeys]
    assert levels == [1200.0, 4700.0]


@pytest.mark.usefixtures("opened")
def test_delete_storey_restacks_the_ones_above(client: TestClient) -> None:
    add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0), ("Level 2", 3.0))
    response = call(client, "DELETE", "storeys/S2")
    assert storeys_view(response) == [("S1", "Ground", 0.0, 3.5), ("S3", "Level 2", 3.5, 3.0)]


def test_storey_used_by_an_element_cannot_be_deleted(client: TestClient, tmp_path: Path) -> None:
    path, project = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    used = project.storeys[0].id
    response = call(client, "DELETE", f"storeys/{used}")
    assert response.status_code == 422
    assert f"unknown storey {used}" in response.json()["detail"]
    assert project_of(call(client, "GET", "grids-storeys")).storeys == project.storeys


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ({"name": "Roof", "height": 0}, "greater than 0"),
        ({"name": "Roof", "height": -3}, "greater than 0"),
        ({"name": "Roof", "height": 20.5}, "less than or equal to 20"),
        ({"name": "Roof", "height": 3, "level_m": 9}, "Extra inputs"),
        ({"name": "Roof"}, "Field required"),
    ],
)
@pytest.mark.usefixtures("opened")
def test_bad_storeys_are_422(client: TestClient, body: dict[str, Any], fragment: str) -> None:
    response = call(client, "POST", "storeys", body)
    assert response.status_code == 422
    assert fragment in str(response.json()["detail"])


@pytest.mark.usefixtures("opened")
def test_duplicate_storey_name_is_422(client: TestClient) -> None:
    add_storeys(client, ("Ground", 3.5))
    response = call(client, "POST", "storeys", {"name": "Ground", "height": 3})
    assert response.status_code == 422
    assert response.json()["detail"] == "duplicate storey name: Ground"


# --- persistence, autosave, errors ---------------------------------------------------


def test_grids_and_storeys_save_and_reopen(client: TestClient, opened: Path) -> None:
    call(client, "POST", "grids", ORTHOGONAL)
    add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0))
    call(client, "POST", "storeys/base-level", {"base_level_m": -0.15})
    before = call(client, "GET", "grids-storeys").json()
    assert client.get(f"{URL}/status", headers=HEADERS).json()["state"] == "pending"
    assert post(client, "close").json() == {"closed": True}
    reopened = post(client, "open", {"path": str(opened)})
    after = call(client, "GET", "grids-storeys").json()
    assert reopened.status_code == 200
    assert after["view"] == before["view"]
    assert after["project"]["grids"] == before["project"]["grids"]
    assert after["project"]["storeys"] == before["project"]["storeys"]


def test_inconsistent_stored_levels_are_refused_on_open(client: TestClient, tmp_path: Path) -> None:
    path, project = full_file(tmp_path)
    storeys = tuple(s.model_copy(update={"level_mm": s.level_mm + 10}) for s in project.storeys)
    save_project(path, project.model_copy(update={"storeys": storeys}))  # skips the checks
    response = post(client, "open", {"path": str(path)})
    assert response.status_code == 422
    assert "job.mtsd" in response.json()["detail"]


@pytest.mark.usefixtures("opened")
def test_unchanged_get_is_not_an_edit(client: TestClient) -> None:
    post(client, "save")
    call(client, "GET", "grids-storeys")
    assert client.get(f"{URL}/status", headers=HEADERS).json()["state"] == "saved"


ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "grids-storeys", None),
    ("POST", "grids", ORTHOGONAL),
    ("PUT", "grids/G1", ORTHOGONAL),
    ("DELETE", "grids/G1", None),
    ("POST", "storeys", {"name": "G", "height": 3}),
    ("PUT", "storeys/S1", {"name": "G", "height": 3}),
    ("DELETE", "storeys/S1", None),
    ("POST", "storeys/order", {"ids": []}),
    ("POST", "storeys/base-level", {"base_level_m": 0}),
]


@pytest.mark.parametrize(("method", "route", "body"), ROUTES)
def test_without_a_project_is_409(client: TestClient, method: str, route: str, body: Any) -> None:
    response = call(client, method, route, body)
    assert response.status_code == 409
    assert response.json()["detail"] == "no project is open"


@pytest.mark.parametrize(("method", "route", "body"), ROUTES)
def test_routes_need_the_token(client: TestClient, method: str, route: str, body: Any) -> None:
    assert client.request(method, f"{URL}/{route}", json=body).status_code == 401


def test_routes_are_in_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    for route in (
        "grids-storeys",
        "grids",
        "grids/{grid_id}",
        "storeys",
        "storeys/{storey_id}",
        "storeys/order",
        "storeys/base-level",
    ):
        assert f"{URL}/{route}" in paths


# --- quick entry and suggested labels (step 2a) ---------------------------------------


def add_grid(client: TestClient, body: dict[str, Any] | None = None) -> Any:
    response = call(client, "POST", "grids", body or {})
    assert response.status_code == 200, response.text
    return response


def lines_of(response: Any, axis: str) -> list[tuple[str, float]]:
    assert response.status_code == 200, response.text
    grid = response.json()["view"]["grids"][0]
    return [(g["label"], g["offset"]) for g in grid["lines"] if g["axis"] == axis]


@pytest.mark.usefixtures("opened")
def test_quick_entry_on_an_empty_axis_starts_at_the_origin(client: TestClient) -> None:
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "5 × 6.0"})
    assert lines_of(response, "x") == [
        ("A", 0.0),
        ("B", 6.0),
        ("C", 12.0),
        ("D", 18.0),
        ("E", 24.0),
        ("F", 30.0),
    ]
    assert response.json()["view"]["grids"][0]["next_labels"] == {"x": "G", "y": "1"}


@pytest.mark.usefixtures("opened")
def test_quick_entry_appends_after_the_last_line(client: TestClient) -> None:
    add_grid(client, ORTHOGONAL)  # A 0, B 6, C 10.5; 1 0, 2 5.25
    response = call(client, "POST", "grids/G1/lines", {"axis": "y", "text": "2x4.5"})
    assert lines_of(response, "y") == [("1", 0.0), ("2", 5.25), ("3", 9.75), ("4", 14.25)]
    assert lines_of(response, "x") == [("A", 0.0), ("B", 6.0), ("C", 10.5)]


@pytest.mark.usefixtures("opened")
def test_labels_skip_i_and_o_by_default(client: TestClient) -> None:
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "15 x 3"})
    labels = [label for label, _ in lines_of(response, "x")]
    assert labels == list("ABCDEFGHJKLMNPQR")


@pytest.mark.usefixtures("opened")
def test_labels_keep_i_and_o_when_the_setting_is_off(client: TestClient) -> None:
    project = project_of(call(client, "GET", "grids-storeys"))
    settings = project.settings.model_copy(update={"skip_io_labels": False})
    assert (
        post(client, "settings", {"settings": settings.model_dump(mode="json")}).status_code == 200
    )
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "9 x 3"})
    assert [label for label, _ in lines_of(response, "x")] == list("ABCDEFGHIJ")


@pytest.mark.usefixtures("opened")
def test_text_and_count_plus_spacing_give_the_same_grid(client: TestClient) -> None:
    add_grid(client)
    add_grid(client)
    by_text = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "3 × 6.0"})
    by_count = call(client, "POST", "grids/G2/lines", {"axis": "x", "count": 3, "spacing": 6.0})
    grids = project_of(by_count).grids
    assert grids[0].lines == grids[1].lines
    assert project_of(by_text).grids[0].lines == grids[0].lines


@pytest.mark.usefixtures("opened")
def test_one_line_with_spacing_and_a_given_label(client: TestClient) -> None:
    add_grid(client, ORTHOGONAL)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "spacing": 3, "label": "C1"})
    assert lines_of(response, "x")[-1] == ("C1", 13.5)
    assert response.json()["view"]["grids"][0]["next_labels"]["x"] == "C2"


@pytest.mark.usefixtures("opened")
def test_suggested_label_skips_labels_used_on_the_other_axis(client: TestClient) -> None:
    add_grid(
        client,
        {
            "lines": [
                {"label": "A", "axis": "x", "offset": 0},
                {"label": "B", "axis": "y", "offset": 0},
            ]
        },
    )
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "6"})
    assert lines_of(response, "x") == [("A", 0.0), ("C", 6.0)]


@pytest.mark.usefixtures("opened")
def test_next_labels_in_the_view(client: TestClient) -> None:
    response = add_grid(
        client,
        {
            "lines": [
                {"label": "Roof", "axis": "x", "offset": 0},
                {"label": "9", "axis": "y", "offset": 0},
            ]
        },
    )
    assert response.json()["view"]["grids"][0]["next_labels"] == {"x": None, "y": "10"}


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"axis": "x", "text": "5 x 6,0"},
            "no commas (use a decimal point, no thousands separator)",
        ),
        ({"axis": "x", "text": "lots"}, '"lots" is not a bay entry'),
        ({"axis": "x", "text": "101 x 6"}, "number of bays must be 1 to 100, got 101"),
        ({"axis": "x", "text": "5 x 0"}, "bay spacing must be more than 0 m"),
        ({"axis": "x", "spacing": 0}, "bay spacing must be more than 0 m"),
        ({"axis": "x", "spacing": -3}, "bay spacing must be more than 0 m"),
        ({"axis": "x", "count": 0, "spacing": 6}, "greater than or equal to 1"),
        ({"axis": "x", "count": 101, "spacing": 6}, "less than or equal to 100"),
        ({"axis": "x", "count": 2, "spacing": 6, "label": "Z"}, "only when one line is added"),
        ({"axis": "x", "text": "6", "spacing": 6}, "give text or spacing, not both"),
        ({"axis": "x"}, "the x axis already has lines; give the spacing of the new line"),
        ({"axis": "x", "count": 2}, "count goes with spacing"),
        ({"axis": "x", "text": "2 x 6", "count": 2}, "count goes with spacing"),
        ({"axis": "x", "spacing": 3, "label": "A"}, "line labels must be unique"),
        ({"axis": "z", "text": "6"}, "Input should be 'x' or 'y'"),
    ],
)
@pytest.mark.usefixtures("opened")
def test_bad_quick_entries_are_422_and_change_nothing(
    client: TestClient, body: dict[str, Any], message: str
) -> None:
    before = project_of(add_grid(client, ORTHOGONAL)).grids
    response = call(client, "POST", "grids/G1/lines", body)
    assert response.status_code == 422
    assert message in str(response.json()["detail"])
    assert project_of(call(client, "GET", "grids-storeys")).grids == before


@pytest.mark.usefixtures("opened")
def test_no_label_to_suggest_is_422(client: TestClient) -> None:
    add_grid(client, {"lines": [{"label": "Roof", "axis": "x", "offset": 0}]})
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "6"})
    assert response.status_code == 422
    assert response.json()["detail"] == "no label follows Roof; give the label of the new line"
    named = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "6", "label": "R2"})
    assert lines_of(named, "x") == [("Roof", 0.0), ("R2", 6.0)]


@pytest.mark.usefixtures("opened")
def test_quick_entry_on_unknown_grid_is_404(client: TestClient) -> None:
    response = call(client, "POST", "grids/G9/lines", {"axis": "x", "text": "6"})
    assert response.status_code == 404


def test_quick_entry_needs_a_project_and_the_token(client: TestClient) -> None:
    body = {"axis": "x", "text": "6"}
    assert call(client, "POST", "grids/G1/lines", body).status_code == 409
    assert client.post(f"{URL}/grids/G1/lines", json=body).status_code == 401
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    assert f"{URL}/grids/{{grid_id}}/lines" in paths


# --- first line at the origin (founder, unit 3.4) -------------------------------------


@pytest.mark.usefixtures("opened")
def test_spacing_input_and_quick_entry_give_the_same_grid(client: TestClient) -> None:
    by_spacing = {
        "lines": [
            {"label": "A", "axis": "x", "spacing": 0},
            *({"label": label, "axis": "x", "spacing": 6.0} for label in "BCDEF"),
        ]
    }
    add_grid(client, by_spacing)
    add_grid(client)
    call(client, "POST", "grids/G2/lines", {"axis": "x", "text": "5 × 6.0"})
    grids = project_of(call(client, "GET", "grids-storeys")).grids
    assert grids[0].lines == grids[1].lines
    assert [line.offset_mm for line in grids[0].lines] == [0, 6000, 12000, 18000, 24000, 30000]


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.usefixtures("opened")
def test_first_line_by_spacing_must_have_spacing_0(client: TestClient, axis: str) -> None:
    body = {"lines": [{"label": "A", "axis": axis, "spacing": 3}]}
    response = call(client, "POST", "grids", body)
    assert response.status_code == 422
    assert response.json()["detail"] == (
        f"line A: the first line on the {axis} axis is at the grid origin,"
        " so its spacing must be 0 (or give offset)"
    )
    assert project_of(call(client, "GET", "grids-storeys")).grids == ()


@pytest.mark.usefixtures("opened")
def test_offset_input_stays_absolute_for_the_first_line(client: TestClient) -> None:
    body = {
        "lines": [
            {"label": "A", "axis": "x", "offset": 2.5},
            {"label": "B", "axis": "x", "spacing": 6},
        ]
    }
    response = add_grid(client, body)
    assert lines_of(response, "x") == [("A", 2.5), ("B", 8.5)]
    spacings = [g["spacing"] for g in response.json()["view"]["grids"][0]["lines"]]
    assert spacings == [None, 6.0]


@pytest.mark.usefixtures("opened")
def test_view_carries_engine_display_text(client: TestClient) -> None:
    add_storeys(client, ("Ground", 3.5), ("Level 1", 3.0))
    call(client, "POST", "storeys/base-level", {"base_level_m": -1.2})
    response = add_grid(
        client,
        {
            "grid_type": "skewed",
            "origin_x": 12,
            "origin_y": -0.3,
            "angle_deg": 30,
            "lines": [
                {"label": "A", "axis": "x", "offset": 0},
                {"label": "B", "axis": "x", "spacing": 6},
            ],
        },
    )
    view = response.json()["view"]
    assert view["base_level_text"] == "\N{MINUS SIGN}1.200"
    assert [(s["level_text"], s["height_text"]) for s in view["storeys"]] == [
        ("\N{MINUS SIGN}1.200", "3.500"),
        ("+2.300", "3.000"),
    ]
    grid = view["grids"][0]
    assert (grid["origin_x_text"], grid["origin_y_text"], grid["angle_text"]) == (
        "12.000",
        "-0.300",
        "30.000",
    )
    assert [(g["offset_text"], g["spacing_text"]) for g in grid["lines"]] == [
        ("0.000", None),
        ("6.000", "6.000"),
    ]


# --- the first line of an empty axis (founder, step 2b) ---------------------------------


@pytest.mark.usefixtures("opened")
def test_first_line_alone_goes_at_the_origin_with_the_suggested_label(client: TestClient) -> None:
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x"})
    assert lines_of(response, "x") == [("A", 0.0)]
    response = call(client, "POST", "grids/G1/lines", {"axis": "y", "label": "Y1"})
    assert lines_of(response, "y") == [("Y1", 0.0)]
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "spacing": 5})
    assert lines_of(response, "x") == [("A", 0.0), ("B", 5.0)]


@pytest.mark.usefixtures("opened")
def test_spacing_alone_on_an_empty_axis_is_refused(client: TestClient) -> None:
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "spacing": 6, "label": "A"})
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "the first line on the x axis is at the grid origin; add it without a spacing"
    )
    assert project_of(call(client, "GET", "grids-storeys")).grids[0].lines == ()


@pytest.mark.usefixtures("opened")
def test_bays_on_an_empty_axis_still_start_with_the_origin_line(client: TestClient) -> None:
    add_grid(client)
    by_count = call(client, "POST", "grids/G1/lines", {"axis": "x", "count": 1, "spacing": 6})
    assert lines_of(by_count, "x") == [("A", 0.0), ("B", 6.0)]
    by_text = call(client, "POST", "grids/G1/lines", {"axis": "y", "text": "6.0"})
    assert lines_of(by_text, "y") == [("1", 0.0), ("2", 6.0)]


# --- length unit setting (founder, unit 3.4): mm default, or m --------------------------


def create_in(client: TestClient, tmp_path: Path, unit: str | None) -> None:
    body: dict[str, Any] = {"path": str(tmp_path / f"job-{unit}.mtsd")}
    if unit is not None:
        body["settings"] = {"length_unit": unit}
    assert post(client, "create", body).status_code == 200


def build(client: TestClient, spacing: float, bays: str, height: float, origin: float) -> Any:
    add_grid(
        client,
        {
            "origin_x": origin,
            "lines": [
                {"label": "A", "axis": "x", "spacing": 0},
                {"label": "B", "axis": "x", "spacing": spacing},
            ],
        },
    )
    call(client, "POST", "grids/G1/lines", {"axis": "y", "text": bays})
    return add_storeys(client, ("Ground", height))


def test_new_projects_use_mm(client: TestClient, tmp_path: Path) -> None:
    create_in(client, tmp_path, None)
    view = call(client, "GET", "grids-storeys").json()["view"]
    assert (view["length_unit"], view["length_unit_label"], view["bay_entry_example"]) == (
        "mm",
        "mm",
        "5 × 6000",
    )


def test_same_grid_in_mm_and_in_m_is_identical(tmp_path: Path) -> None:
    in_mm, in_m = TestClient(create_app(TOKEN)), TestClient(create_app(TOKEN))
    create_in(in_mm, tmp_path, "mm")
    create_in(in_m, tmp_path, "m")
    mm = project_of(build(in_mm, 6000, "3 × 4500", 3500, 1200))
    m = project_of(build(in_m, 6.0, "3 × 4.5", 3.5, 1.2))
    assert mm.grids == m.grids
    assert mm.storeys == m.storeys
    assert [line.offset_mm for line in mm.grids[0].lines] == [0, 6000, 0, 4500, 9000, 13500]


def test_view_text_follows_the_length_unit_and_levels_stay_in_m(tmp_path: Path) -> None:
    texts = {}
    for unit, args in (("mm", (6000, "2x4500", 3500, 1200)), ("m", (6.0, "2x4.5", 3.5, 1.2))):
        client = TestClient(create_app(TOKEN))
        create_in(client, tmp_path, unit)
        build(client, *args)
        response = call(client, "POST", "storeys", {"name": "Level 1", "height": args[2]})
        view = response.json()["view"]
        grid = view["grids"][0]
        texts[unit] = (
            view["length_unit_label"],
            grid["origin_x_text"],
            [(g["offset_text"], g["spacing_text"]) for g in grid["lines"]],
            [(s["height_text"], s["level_text"]) for s in view["storeys"]],
            (
                grid["lines"][1]["offset"],
                view["storeys"][0]["height"],
                view["storeys"][1]["level_m"],
            ),
        )
    assert texts["mm"] == (
        "mm",
        "1200",
        [("0", None), ("6000", "6000"), ("0", None), ("4500", "4500"), ("9000", "4500")],
        [("3500", "±0.000"), ("3500", "+3.500")],
        (6000.0, 3500.0, 3.5),
    )
    assert texts["m"] == (
        "m",
        "1.200",
        [
            ("0.000", None),
            ("6.000", "6.000"),
            ("0.000", None),
            ("4.500", "4.500"),
            ("9.000", "4.500"),
        ],
        [("3.500", "±0.000"), ("3.500", "+3.500")],
        (6.0, 3.5, 3.5),
    )


def test_quick_entry_in_mm(client: TestClient, tmp_path: Path) -> None:
    create_in(client, tmp_path, None)
    add_grid(client)
    response = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "5 × 6000"})
    assert [line.offset_mm for line in project_of(response).grids[0].lines] == [
        0,
        6000,
        12000,
        18000,
        24000,
        30000,
    ]
    bad = call(client, "POST", "grids/G1/lines", {"axis": "x", "text": "2 x 6,000"})
    assert bad.status_code == 422
    assert bad.json()["detail"] == (
        '"2 x 6,000": no commas (use a decimal point, no thousands separator), e.g. "5 × 6000"'
    )
    zero = call(client, "POST", "grids/G1/lines", {"axis": "x", "spacing": 0})
    assert zero.json()["detail"] == "bay spacing must be more than 0 mm, got 0"


def test_switching_the_unit_changes_only_the_view_and_marks_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    create_in(client, tmp_path, None)
    before = project_of(build(client, 6000, "2x4500", 3500, 0))
    settings = before.settings.model_copy(update={"length_unit": "m"})
    response = post(client, "settings", {"settings": settings.model_dump(mode="json")})
    assert response.status_code == 200
    assert response.json()["marked_out_of_date"] == 0
    after = call(client, "GET", "grids-storeys").json()
    assert Project.model_validate(after["project"]).grids == before.grids
    assert after["view"]["grids"][0]["lines"][1]["offset_text"] == "6.000"
    assert after["view"]["storeys"][0]["height_text"] == "3.500"


def test_a_file_without_the_setting_opens_in_mm(client: TestClient, tmp_path: Path) -> None:
    path, project = full_file(tmp_path)
    data = project.settings.model_dump()
    data.pop("length_unit")
    assert ProjectSettings.model_validate(data).length_unit == "mm"
    assert post(client, "open", {"path": str(path)}).status_code == 200
    assert call(client, "GET", "grids-storeys").json()["view"]["length_unit"] == "mm"


def test_length_unit_is_not_part_of_the_design_basis() -> None:
    settings = ProjectSettings()
    assert (
        settings.model_copy(update={"length_unit": "m"}).design_basis() == settings.design_basis()
    )


def test_unknown_length_unit_is_422(client: TestClient, tmp_path: Path) -> None:
    body = {"path": str(tmp_path / "job.mtsd"), "settings": {"length_unit": "cm"}}
    assert post(client, "create", body).status_code == 422
