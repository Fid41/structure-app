"""GET /results/column-loads and /results/column-loads.csv (spec 17 step 4, 17b-2)."""

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

HEADERS = {TOKEN_HEADER: "t"}


def test_routes_answer_with_the_table_and_the_csv(tmp_path: Path) -> None:
    client = TestClient(create_app("t"))
    path = tmp_path / "Block A.mtsd"
    body = {"path": str(path), "settings": {"name": "Block Ä"}}
    assert client.post("/api/v1/project/create", json=body, headers=HEADERS).status_code == 200
    table = client.get("/api/v1/results/column-loads", headers=HEADERS)
    assert table.status_code == 200
    assert table.json() == {
        "code_label": "BS 8110 Amd 3",
        "imposed_reduction": True,
        "note": "Wind combinations are added in spec 16",
        "combinations": [
            {
                "name": "ULS 1: dead + imposed",
                "clause": table.json()["combinations"][0]["clause"],
                "qk_used": "Qk,reduced",
            }
        ],
        "rows": [],
    }
    csv = client.get("/api/v1/results/column-loads.csv", headers=HEADERS)
    assert csv.status_code == 200
    assert csv.headers["content-type"] == "text/csv; charset=utf-8"
    # a plain ASCII file name in the header
    assert csv.headers["content-disposition"] == 'attachment; filename="Block --column-loads.csv"'
    assert csv.content.startswith(b"\xef\xbb\xbf")
    text = csv.content.decode("utf-8-sig")
    assert text.startswith("Column loads\r\nProject,Block Ä\r\n")
    assert f"Date,{date.today().isoformat()}" in text
    client.post("/api/v1/project/close", headers=HEADERS)


def test_routes_need_a_project_and_the_token() -> None:
    client = TestClient(create_app("t"))
    for route in ("column-loads", "column-loads.csv"):
        assert client.get(f"/api/v1/results/{route}", headers=HEADERS).status_code == 409
        assert client.get(f"/api/v1/results/{route}").status_code == 401


def test_routes_are_in_the_openapi_schema() -> None:
    schema = create_app("t").openapi()
    assert "/api/v1/results/column-loads" in schema["paths"]
    csv = schema["paths"]["/api/v1/results/column-loads.csv"]["get"]["responses"]["200"]
    assert "text/csv; charset=utf-8" in csv["content"]
