"""GET /api/v1/project/loads/combinations (spec 14 step 1): load types, the concrete unit
weight used for self-weight and the code's combinations for the selected load types;
reading only. The concrete unit weight setting is part of the design basis."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from engine.api import create_app
from engine.model.loads import Loads
from engine.model.settings import ProjectSettings, affects_design

from .test_commands import URL, call
from .test_project import HEADERS, TOKEN

ROUTE = "project/loads/combinations"


def create(client: TestClient, path: Path, settings: dict[str, Any] | None = None) -> None:
    call(client, "POST", "project/create", {"path": str(path), "settings": settings or {}})


def test_new_bs8110_project_dead_and_imposed(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    create(client, tmp_path / "job.mtsd")
    before = call(client, "GET", "project/current")
    body = call(client, "GET", ROUTE)
    assert body["code_label"] == "BS 8110 Amd 3"
    assert [
        (t["id"], t["selected"], t["required"], t["code_action"]) for t in body["load_types"]
    ] == [
        ("dead", True, True, "dead"),
        ("superimposed_dead", False, False, "dead"),
        ("imposed", True, False, "imposed"),
        ("roof_imposed", False, False, "imposed"),
        ("wind", False, False, "wind"),
    ]
    assert (body["concrete_unit_weight_kN_per_m3"], body["concrete_unit_weight_is_default"]) == (
        24,
        True,
    )
    # wind not selected: only the dead + imposed combinations (BS 8110 Table 2.1, SLS)
    assert [c["name"] for c in body["combinations"]] == [
        "ULS 1: dead + imposed",
        "SLS 1: dead + imposed",
    ]
    uls = body["combinations"][0]
    assert uls["limit_state"] == "ULS"
    assert "Table 2.1" in uls["clause"]
    assert [(f["load_type"], f["name"], f["adverse"], f["beneficial"]) for f in uls["factors"]] == [
        ("dead", "Dead", 1.4, 1.0),
        ("imposed", "Imposed", 1.6, 0.0),
    ]
    assert call(client, "GET", "project/current") == before  # reading only


def test_ec2_project_and_a_given_unit_weight(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    create(client, tmp_path / "job.mtsd", {"code": "EC2"})
    body = call(client, "GET", ROUTE)
    assert body["code_label"] == "EC2 UK NA"
    assert body["concrete_unit_weight_kN_per_m3"] == 25
    names = [c["name"] for c in body["combinations"]]
    assert names[0] == "ULS 6.10: dead + imposed"
    assert all("wind" not in n for n in names)
    lead = body["combinations"][0]["factors"]
    assert [(f["load_type"], f["text"]) for f in lead] == [
        ("dead", "γG,sup = 1.35"),
        ("imposed", "γQ = 1.5"),
    ]
    settings = call(client, "GET", "project/current")["project"]["settings"]
    settings["concrete_unit_weight_kN_per_m3"] = 23.5
    call(client, "POST", "project/settings", {"settings": settings})
    body = call(client, "GET", ROUTE)
    assert (body["concrete_unit_weight_kN_per_m3"], body["concrete_unit_weight_is_default"]) == (
        23.5,
        False,
    )
    assert body["concrete_unit_weight_code_default_kN_per_m3"] == 25


def test_needs_a_project_and_the_token() -> None:
    client = TestClient(create_app(TOKEN))
    assert client.get(f"{URL}/{ROUTE}", headers=HEADERS).status_code == 409
    assert client.get(f"{URL}/{ROUTE}").status_code == 401
    assert f"{URL}/{ROUTE}" in client.app.openapi()["paths"]  # type: ignore[attr-defined]


def test_dead_is_always_selected_and_types_once() -> None:
    with pytest.raises(ValidationError, match="dead is always selected"):
        Loads(selected_types=("imposed",))
    with pytest.raises(ValidationError, match="selected twice"):
        Loads(selected_types=("dead", "imposed", "imposed"))
    assert Loads.model_validate({"selected_types": ["dead", "imposed", "wind"]}).selected_types == (
        "dead",
        "imposed",
        "wind",
    )  # files saved before spec 14 open unchanged


def test_unit_weight_is_design_basis_and_positive() -> None:
    base = ProjectSettings()
    assert affects_design(base, base.model_copy(update={"concrete_unit_weight_kN_per_m3": 25.0}))
    for bad in (0, -24, float("inf")):
        with pytest.raises(ValidationError):
            ProjectSettings(concrete_unit_weight_kN_per_m3=bad)


def test_imposed_load_reduction_is_design_basis_and_on_by_default() -> None:
    base = ProjectSettings()
    assert base.imposed_load_reduction is True
    assert affects_design(base, base.model_copy(update={"imposed_load_reduction": False}))
    saved = base.model_dump()
    del saved["imposed_load_reduction"]  # a file saved before spec 15 step 3
    assert ProjectSettings.model_validate(saved).imposed_load_reduction is True
