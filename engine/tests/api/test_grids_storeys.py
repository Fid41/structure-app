"""/api/v1/project grids and storeys (spec 09 step 1): CRUD, m → mm, stacked levels."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.project_store import save_project
from engine.model.project import Project

from .test_project import HEADERS, TOKEN, full_file, post

URL = "/api/v1/project"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


@pytest.fixture
def opened(client: TestClient, tmp_path: Path) -> Path:
    path = tmp_path / "job.mtsd"
    assert post(client, "create", {"path": str(path)}).status_code == 200
    return path


def call(client: TestClient, method: str, route: str, body: Any = None) -> Any:
    return client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)


def project_of(response: Any) -> Project:
    assert response.status_code == 200, response.text
    return Project.model_validate(response.json()["project"])


ORTHOGONAL = {
    "lines": [
        {"label": "A", "axis": "x", "spacing_m": 0},
        {"label": "B", "axis": "x", "spacing_m": 6},
        {"label": "C", "axis": "x", "spacing_m": 4.5},
        {"label": "1", "axis": "y", "offset_m": 0},
        {"label": "2", "axis": "y", "offset_m": 5.25},
    ]
}


def storeys_view(response: Any) -> list[tuple[str, str, float, float]]:
    return [
        (s["id"], s["name"], s["level_m"], s["height_m"])
        for s in response.json()["view"]["storeys"]
    ]


def add_storeys(client: TestClient, *rows: tuple[str, float]) -> Any:
    response = None
    for name, height_m in rows:
        response = call(client, "POST", "storeys", {"name": name, "height_m": height_m})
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
    assert [(g["offset_m"], g["spacing_m"]) for g in lines] == [
        (0.0, 0.0),
        (6.0, 6.0),
        (10.5, 4.5),
        (0.0, 0.0),
        (5.25, 5.25),
    ]


@pytest.mark.usefixtures("opened")
def test_spacing_and_offset_inputs_give_the_same_grid(client: TestClient) -> None:
    by_offset = {
        "lines": [
            {"label": "A", "axis": "x", "offset_m": 0},
            {"label": "B", "axis": "x", "offset_m": 6},
            {"label": "C", "axis": "x", "offset_m": 10.5},
            {"label": "1", "axis": "y", "spacing_m": 0},
            {"label": "2", "axis": "y", "spacing_m": 5.25},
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
        "origin_x_m": 12,
        "origin_y_m": -0.3,
        "angle_deg": 30,
        "lines": [{"label": "X1", "axis": "x", "spacing_m": 0}],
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
    assert (view["origin_x_m"], view["origin_y_m"], view["angle_deg"]) == (12.0, -0.3, 30.0)


@pytest.mark.usefixtures("opened")
def test_edit_and_delete_grid(client: TestClient) -> None:
    call(client, "POST", "grids", ORTHOGONAL)
    edited = {"lines": [{"label": "A", "axis": "x", "spacing_m": 0}]}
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
                    {"label": "A", "axis": "x", "spacing_m": 0},
                    {"label": "B", "axis": "x", "spacing_m": 0},
                ]
            },
            "grid G1: spacing from line A to B is 0.000 m; it must be more than 0",
        ),
        (
            {
                "lines": [
                    {"label": "A", "axis": "x", "offset_m": 6},
                    {"label": "B", "axis": "x", "offset_m": 2},
                ]
            },
            "spacing from line A to B is -4.000 m",
        ),
        (
            {
                "lines": [
                    {"label": "A", "axis": "x", "offset_m": 0},
                    {"label": "A", "axis": "y", "offset_m": 0},
                ]
            },
            "line labels must be unique",
        ),
        ({"grid_type": "skewed", "angle_deg": 0}, "use an orthogonal grid for 0°"),
        ({"angle_deg": 10}, "an orthogonal grid has angle 0"),
        (
            {"lines": [{"label": "A", "axis": "x", "spacing_m": 1, "offset_m": 1}]},
            "line A: give either spacing_m or offset_m",
        ),
        ({"lines": [{"label": "A", "axis": "x"}]}, "give either spacing_m or offset_m"),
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
            {"label": "A", "axis": "x", "offset_m": 1},
            {"label": "B", "axis": "x", "offset_m": 1},
        ]
    }
    assert call(client, "PUT", "grids/G1", bad).status_code == 422
    assert project_of(call(client, "GET", "grids-storeys")).grids == before


@pytest.mark.usefixtures("opened")
def test_unknown_ids_are_404(client: TestClient) -> None:
    for method, route, body in (
        ("PUT", "grids/G9", ORTHOGONAL),
        ("DELETE", "grids/G9", None),
        ("PUT", "storeys/S9", {"name": "x", "height_m": 3}),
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
    response = call(client, "PUT", "storeys/S1", {"name": "Ground floor", "height_m": 4.0})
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
        ({"name": "Roof", "height_m": 0}, "greater than 0"),
        ({"name": "Roof", "height_m": -3}, "greater than 0"),
        ({"name": "Roof", "height_m": 20.5}, "less than or equal to 20"),
        ({"name": "Roof", "height_m": 3, "level_m": 9}, "Extra inputs"),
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
    response = call(client, "POST", "storeys", {"name": "Ground", "height_m": 3})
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
    ("POST", "storeys", {"name": "G", "height_m": 3}),
    ("PUT", "storeys/S1", {"name": "G", "height_m": 3}),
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
