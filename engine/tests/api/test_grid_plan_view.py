"""Plan geometry in the grids/storeys view for the canvas (spec 09 step 3, unit 3.5a).

World coordinates stay in mm whatever the project length unit; dimension text and the
cursor format follow the length unit (founder, unit 3.5).
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app

from .test_project import HEADERS, TOKEN, post

URL = "/api/v1/project"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def open_project(client: TestClient, tmp_path: Path, unit: str) -> None:
    body = {"path": str(tmp_path / "job.mtsd"), "settings": {"length_unit": unit}}
    assert post(client, "create", body).status_code == 200


def call(client: TestClient, method: str, route: str, body: Any = None) -> Any:
    response = client.request(method, f"{URL}/{route}", json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["view"]


def lines_mm(scale: float) -> list[dict[str, Any]]:
    return [
        {"label": "A", "axis": "x", "offset": 0},
        {"label": "B", "axis": "x", "offset": 6000 / scale},
        {"label": "C", "axis": "x", "offset": 12000 / scale},
        {"label": "1", "axis": "y", "offset": 0},
        {"label": "2", "axis": "y", "offset": 4500 / scale},
    ]


@pytest.mark.parametrize(("unit", "scale"), [("mm", 1), ("m", 1000)])
def test_lines_extent_and_dimensions_in_world_mm(
    client: TestClient, tmp_path: Path, unit: str, scale: float
) -> None:
    open_project(client, tmp_path, unit)
    view = call(client, "POST", "grids", {"lines": lines_mm(scale)})
    g = view["grids"][0]
    a, line_1 = g["lines"][0], g["lines"][3]
    assert a["start"] == {"x_mm": 0, "y_mm": -1500}
    assert a["end"] == {"x_mm": 0, "y_mm": 6000}
    assert a["direction"] == {"x": 0, "y": 1}
    assert line_1["start"] == {"x_mm": -1500, "y_mm": 0}
    assert line_1["end"] == {"x_mm": 13500, "y_mm": 0}
    assert view["plan_extent"] == {
        "min_x_mm": -1500,
        "min_y_mm": -1500,
        "max_x_mm": 13500,
        "max_y_mm": 6000,
    }
    rows = g["dimensions"]
    assert [(r["axis"], r["kind"], r["row"]) for r in rows] == [
        ("x", "bays", 0),
        ("x", "overall", 1),
        ("y", "bays", 0),
    ]
    assert rows[0]["points"] == [
        {"x_mm": 0, "y_mm": -1500},
        {"x_mm": 6000, "y_mm": -1500},
        {"x_mm": 12000, "y_mm": -1500},
    ]
    assert rows[0]["outward"] == {"x": 0, "y": -1}
    assert rows[2]["text_angle_deg"] == 90
    texts = {
        "mm": (["6000", "6000"], ["12000"], ["4500"]),
        "m": (["6.000", "6.000"], ["12.000"], ["4.500"]),
    }
    assert tuple(r["texts"] for r in rows) == texts[unit]


@pytest.mark.parametrize(
    ("unit", "cursor"),
    [
        ("mm", {"mm_per_unit": 1.0, "decimals": 0, "unit_label": "mm"}),
        ("m", {"mm_per_unit": 1000.0, "decimals": 3, "unit_label": "m"}),
    ],
)
def test_cursor_format_follows_the_length_unit(
    client: TestClient, tmp_path: Path, unit: str, cursor: dict[str, Any]
) -> None:
    open_project(client, tmp_path, unit)
    assert call(client, "GET", "grids-storeys")["cursor"] == cursor


def test_no_grid_lines_no_extent(client: TestClient, tmp_path: Path) -> None:
    open_project(client, tmp_path, "mm")
    assert call(client, "GET", "grids-storeys")["plan_extent"] is None
    view = call(client, "POST", "grids", {"lines": []})
    assert view["plan_extent"] is None
    assert view["grids"][0]["dimensions"] == []


def test_skewed_points_are_rounded_world_mm(client: TestClient, tmp_path: Path) -> None:
    open_project(client, tmp_path, "mm")
    body = {
        "grid_type": "skewed",
        "angle_deg": 30,
        "origin_x": 1000,
        "origin_y": 2000,
        "lines": [
            {"label": "A", "axis": "x", "offset": 0},
            {"label": "B", "axis": "x", "offset": 6000},
            {"label": "1", "axis": "y", "offset": 0},
            {"label": "2", "axis": "y", "offset": 4000},
        ],
    }
    g = call(client, "POST", "grids", body)["grids"][0]
    b = g["lines"][1]
    # Hand calc in tests/model/test_grid_geometry.py, rounded to 1 µm.
    assert b["start"] == {"x_mm": 6946.152, "y_mm": 3700.962}
    assert b["end"] == {"x_mm": 3446.152, "y_mm": 9763.14}
    assert g["dimensions"][1]["text_angle_deg"] == -60


def test_view_intersections_of_visible_grids(client: TestClient, tmp_path: Path) -> None:
    open_project(client, tmp_path, "mm")
    call(client, "POST", "grids", {"lines": lines_mm(1)})  # A B C / 1 2
    view = call(
        client,
        "POST",
        "grids",
        {"origin_x": 3000, "origin_y": 2000, "lines": [{"label": "P", "axis": "x", "offset": 0}]},
    )
    found = [(i["label"], i["point"], i["sources"]) for i in view["intersections"]]
    assert len(found) == 7  # 6 within G1, 1 between grids
    assert found[0] == (
        "A/1",
        {"x_mm": 0, "y_mm": 0},
        [{"grid_id": "G1", "line_label": "A"}, {"grid_id": "G1", "line_label": "1"}],
    )
    # G2 P (x 3000, drawn y 500..13500) crosses G1 2 (y 4500), not G1 1 (y 0).
    assert found[-1] == (
        "G1 2 × G2 P",
        {"x_mm": 3000, "y_mm": 4500},
        [{"grid_id": "G1", "line_label": "2"}, {"grid_id": "G2", "line_label": "P"}],
    )
    hidden = call(client, "POST", "grids/G2/visibility", {"visible": False})
    assert [i["label"] for i in hidden["intersections"]] == [
        "A/1",
        "A/2",
        "B/1",
        "B/2",
        "C/1",
        "C/2",
    ]
    none = call(client, "POST", "grids/G1/visibility", {"visible": False})
    assert none["intersections"] == []
