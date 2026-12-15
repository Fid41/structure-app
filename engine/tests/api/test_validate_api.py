"""POST /api/v1/validate (spec 12 step 1): the report, errors first; reading only."""

from pathlib import Path

from fastapi.testclient import TestClient

from engine.api import create_app

from .test_commands import URL, call, open_with_grid
from .test_project import HEADERS, TOKEN
from .test_validation_rules import Model


def test_report_lists_errors_first_with_counts_and_zoom_boxes(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    model = Model(client)
    column = model.column((0, 0))  # no foundation: a warning
    beam = model.beam((0, 0), (6000, 0))  # its far end is unsupported: an error
    before = call(client, "GET", "project/grids-storeys")
    report = call(client, "POST", "validate")
    assert (report["error_count"], report["warning_count"], report["can_analyse"]) == (1, 1, False)
    assert report["summary_text"] == "1 error, 1 warning"
    assert [i["rule_id"] for i in report["issues"]] == ["BEAM_END_UNSUPPORTED", "NO_FOUNDATION"]
    first = report["issues"][0]
    assert first == {
        "rule_id": "BEAM_END_UNSUPPORTED",
        "severity": "error",
        "select_keys": [f"element:{beam}"],
        "storey_id": "S1",
        "message": f"{beam}: end at N2 is not supported by a column, wall or beam",
        "fix": f"Add a column at N2, or end {beam} on a beam or wall.",
        "clause": None,
        "extent": {"min_x_mm": 0.0, "min_y_mm": -115.0, "max_x_mm": 6000.0, "max_y_mm": 115.0},
        "action": None,  # spec 22 step 2d (additive): only some foundation warnings carry one
    }
    assert report["issues"][1]["select_keys"] == [f"element:{column}"]
    # reading only: nothing changed, nothing recorded
    after = call(client, "GET", "project/grids-storeys")
    assert after["project"] == before["project"]
    assert after["history"] == before["history"]


def test_valid_model_can_be_analysed(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    report = call(client, "POST", "validate")
    assert report == {
        "issues": [],
        "error_count": 0,
        "warning_count": 0,
        "can_analyse": True,
        "summary_text": "0 errors, 0 warnings",
    }


def test_needs_a_project_and_the_token() -> None:
    client = TestClient(create_app(TOKEN))
    assert client.post(f"{URL}/validate", headers=HEADERS).status_code == 409
    assert client.post(f"{URL}/validate").status_code == 401


def test_route_is_in_the_openapi_schema() -> None:
    schema = create_app(TOKEN).openapi()
    assert "/api/v1/validate" in schema["paths"]
    assert "ValidationReportOut" in schema["components"]["schemas"]
