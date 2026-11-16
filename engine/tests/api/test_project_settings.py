"""/api/v1/project: overwrite on create, settings, current, code label (spec 08 step 3a)."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io import project_store
from engine.io.backups import list_backups
from engine.io.errors import ProjectFileError
from engine.io.lock import lock_path
from engine.io.project_store import create_project, open_project, save_project
from engine.io.session import ProjectSession
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

from .test_project import HEADERS, LAST_YEAR, TOKEN, full_file, post


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def settings_body(base: ProjectSettings | None = None, **data: Any) -> dict[str, Any]:
    """`base` (default: new-project settings) with top-level fields or sub-fields replaced."""
    merged = (base or ProjectSettings()).model_dump(mode="json")
    for key, value in data.items():
        merged[key] = {**merged[key], **value} if isinstance(value, dict) else value
    return {"settings": ProjectSettings.model_validate(merged).model_dump(mode="json")}


# --- create with overwrite --------------------------------------------------------------


def test_create_over_an_existing_file_without_overwrite_is_refused(
    client: TestClient, tmp_path: Path
) -> None:
    path, on_disk = full_file(tmp_path)
    response = post(client, "create", {"path": str(path)})
    assert response.status_code == 422
    assert response.json()["detail"] == "job.mtsd already exists"
    assert open_project(path) == on_disk
    assert not lock_path(path).exists()


def test_create_with_overwrite_replaces_the_file(client: TestClient, tmp_path: Path) -> None:
    path, old = full_file(tmp_path)
    response = post(
        client, "create", {"path": str(path), "overwrite": True, "settings": {"name": "New"}}
    )
    assert response.status_code == 200
    new = Project.model_validate(response.json()["project"])
    assert new.settings.name == "New"
    assert new.elements == ()
    assert open_project(path) == new
    # The replaced project stays recoverable as a snapshot.
    snapshots = list_backups(path)
    assert len(snapshots) == 1
    assert open_project(snapshots[0].path) == old


def test_overwrite_of_a_missing_file_just_creates_it(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "new.mtsd"
    assert post(client, "create", {"path": str(path), "overwrite": True}).status_code == 200
    assert path.is_file()
    assert list_backups(path) == []


def test_overwrite_of_a_non_project_file_replaces_it(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "notes.mtsd"
    path.write_text("not a project", encoding="utf-8")
    assert post(client, "create", {"path": str(path), "overwrite": True}).status_code == 200
    assert open_project(path).settings == ProjectSettings()


def test_overwrite_of_the_open_project_is_409(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    response = post(client, "create", {"path": str(path), "overwrite": True})
    assert response.status_code == 409
    assert response.json()["detail"] == "job.mtsd is the open project; close it before replacing it"
    assert open_project(path) == on_disk
    assert lock_path(path).exists()  # still ours, still open


def test_overwrite_of_the_open_project_by_another_spelling_is_409(
    client: TestClient, tmp_path: Path
) -> None:
    path, _ = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    other = tmp_path / "." / "JOB.MTSD" if sys.platform == "win32" else tmp_path / "." / "job.mtsd"
    response = post(client, "create", {"path": str(other), "overwrite": True})
    assert response.status_code == 409
    assert "is the open project" in response.json()["detail"]


def test_overwrite_of_a_file_open_in_another_window_is_409(tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    first, second = TestClient(create_app(TOKEN)), TestClient(create_app(TOKEN))
    assert post(first, "open", {"path": str(path)}).status_code == 200
    lock_before = lock_path(path).read_text(encoding="utf-8")
    response = post(second, "create", {"path": str(path), "overwrite": True})
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "job.mtsd is open in another window; close it there before replacing it"
    )
    assert open_project(path) == on_disk
    assert lock_path(path).read_text(encoding="utf-8") == lock_before


def test_overwrite_of_a_file_locked_by_a_live_process_is_409(
    client: TestClient, tmp_path: Path
) -> None:
    path, on_disk = full_file(tmp_path)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        lock_path(path).write_text(f'{{"pid": {other.pid}, "opened": "x"}}', encoding="utf-8")
        response = post(client, "create", {"path": str(path), "overwrite": True})
    finally:
        other.kill()
        other.wait()
    assert response.status_code == 409
    assert "open in another window" in response.json()["detail"]
    assert open_project(path) == on_disk


def test_overwrite_with_a_crashed_lock_is_allowed(client: TestClient, tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)
    lock_path(path).write_text('{"pid": -1, "opened": "x"}', encoding="utf-8")
    assert post(client, "create", {"path": str(path), "overwrite": True}).status_code == 200


def test_create_refused_while_crashed_lock_keeps_the_lock(
    client: TestClient, tmp_path: Path
) -> None:
    """Refusing without overwrite must not remove the crash marker."""
    path, _ = full_file(tmp_path)
    lock_path(path).write_text('{"pid": -1, "opened": "x"}', encoding="utf-8")
    assert post(client, "create", {"path": str(path)}).status_code == 422
    assert lock_path(path).exists()


def test_crash_mid_overwrite_leaves_the_old_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Session level: a KeyboardInterrupt cannot pass through the HTTP test client."""
    path, old = full_file(tmp_path)
    session = ProjectSession()
    real_write = project_store._write

    def write_then_die(conn: object, project: Project) -> None:
        real_write(conn, project)  # type: ignore[arg-type]
        raise KeyboardInterrupt("power cut")

    monkeypatch.setattr(project_store, "_write", write_then_die)
    with pytest.raises(KeyboardInterrupt):
        session.create(path, ProjectSettings(name="New"), overwrite=True)
    monkeypatch.undo()
    assert open_project(path) == old
    assert not (tmp_path / "job.mtsd.tmp").exists()
    assert not lock_path(path).exists()
    assert session.path is None


# --- code label -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "label"),
    [
        ({}, "BS 8110 Amd 3"),
        ({"code": "EC2", "ec2": {"national_annex": "Recommended (CEN)"}}, "EC2 (CEN)"),
    ],
)
def test_project_responses_carry_the_code_label(
    client: TestClient, tmp_path: Path, settings: dict[str, Any], label: str
) -> None:
    path = tmp_path / "job.mtsd"
    created = post(client, "create", {"path": str(path), "settings": settings})
    assert created.json()["code_label"] == label
    assert post(client, "save").json()["code_label"] == label
    post(client, "close")
    assert post(client, "open", {"path": str(path)}).json()["code_label"] == label


# --- current ----------------------------------------------------------------------------


def test_current_is_null_without_a_project(client: TestClient) -> None:
    response = client.get("/api/v1/project/current", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() is None


def test_current_returns_the_open_project(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    opened = post(client, "open", {"path": str(path)}).json()
    current = client.get("/api/v1/project/current", headers=HEADERS).json()
    assert current == opened
    assert Project.model_validate(current["project"]) == on_disk


# --- settings ---------------------------------------------------------------------------


def test_settings_update_is_autosaved_and_reopens_equal(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    post(client, "create", {"path": str(path)})
    body = settings_body(
        name="Block A", client="Client Ltd", engineer="A. Engineer", code="EC2",
        ec2={"fck_MPa": 35, "fyk_MPa": 500, "national_annex": "Recommended (CEN)"},
        covers={"beam_mm": 35, "foundation_mm": 75}, bar_mark="H",
    )  # fmt: skip
    response = post(client, "settings", body)
    assert response.status_code == 200
    data = response.json()
    assert data["code_label"] == "EC2 (CEN)"
    assert data["marked_out_of_date"] == 0
    expected = ProjectSettings.model_validate(body["settings"])
    assert Project.model_validate(data["project"]).settings == expected
    assert client.get("/api/v1/project/status", headers=HEADERS).json()["state"] == "pending"
    assert post(client, "close").json() == {"closed": True}
    reopened = post(client, "open", {"path": str(path)}).json()
    assert Project.model_validate(reopened["project"]).settings == expected


def open_full(client: TestClient, tmp_path: Path) -> Path:
    path, _ = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    return path


SAMPLE = full_project().settings  # EC2, non-default values


def statuses(response: Any) -> dict[str, str]:
    return {r["element_id"]: r["status"] for r in response.json()["project"]["results"]}


def test_code_change_marks_designed_results_out_of_date(client: TestClient, tmp_path: Path) -> None:
    path = open_full(client, tmp_path)  # B1 fail, C1 out_of_date
    response = post(client, "settings", settings_body(SAMPLE, code="BS8110"))
    assert response.status_code == 200
    assert response.json()["marked_out_of_date"] == 1
    assert statuses(response) == {"B1": "out_of_date", "C1": "out_of_date"}
    post(client, "close")
    assert {r.status for r in open_project(path).results} == {"out_of_date"}


@pytest.mark.parametrize(
    "change",
    [{"ec2": {"fck_MPa": 35}}, {"covers": {"beam_mm": 40}}, {"bar_mark": "T"}],
)
def test_material_cover_and_bar_mark_changes_mark_results(
    client: TestClient, tmp_path: Path, change: dict[str, Any]
) -> None:
    open_full(client, tmp_path)
    response = post(client, "settings", settings_body(SAMPLE, **change))
    assert response.json()["marked_out_of_date"] == 1
    assert statuses(response)["B1"] == "out_of_date"


@pytest.mark.parametrize(
    "change",
    [{"name": "Renamed"}, {"engineer": "B"}, {"client": "C"}, {"bs8110": {"fcu_MPa": 40}}],
)
def test_name_client_engineer_and_unused_code_mark_nothing(
    client: TestClient, tmp_path: Path, change: dict[str, Any]
) -> None:
    open_full(client, tmp_path)
    response = post(client, "settings", settings_body(SAMPLE, **change))
    assert response.json()["marked_out_of_date"] == 0
    assert statuses(response) == {"B1": "fail", "C1": "out_of_date"}


def test_unchanged_settings_are_not_an_edit(client: TestClient, tmp_path: Path) -> None:
    open_full(client, tmp_path)
    response = post(client, "settings", settings_body(SAMPLE))
    assert response.json()["marked_out_of_date"] == 0
    assert client.get("/api/v1/project/status", headers=HEADERS).json()["state"] == "saved"


@pytest.mark.parametrize(
    "settings",
    [
        {"ec2": {"fck_MPa": 55}},
        {"ec2": {"fyk_MPa": 650}},
        {"bs8110": {"fy_MPa": 500}},
        {"covers": {"beam_mm": 5}},
        {"covers": {"beam_mm": 150}},
        {"code": "ACI318"},
        {"name": "x" * 201},
        {"unknown": 1},
    ],
)
def test_bad_settings_are_422_and_change_nothing(
    client: TestClient, tmp_path: Path, settings: dict[str, Any]
) -> None:
    open_full(client, tmp_path)
    before = client.get("/api/v1/project/current", headers=HEADERS).json()
    assert post(client, "settings", {"settings": settings}).status_code == 422
    assert client.get("/api/v1/project/current", headers=HEADERS).json() == before


def test_bad_settings_on_create_are_422(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "new.mtsd"
    body = {"path": str(path), "settings": {"ec2": {"fck_MPa": 60}}}
    assert post(client, "create", body).status_code == 422
    assert not path.exists()


def test_settings_without_a_project_is_409(client: TestClient) -> None:
    response = post(client, "settings", settings_body())
    assert response.status_code == 409
    assert response.json()["detail"] == "no project is open"


def test_new_routes_need_the_token(client: TestClient) -> None:
    assert client.get("/api/v1/project/current").status_code == 401
    assert client.post("/api/v1/project/settings", json=settings_body()).status_code == 401


def test_new_routes_are_in_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    assert "/api/v1/project/current" in paths
    assert "/api/v1/project/settings" in paths


def test_store_create_overwrite_flag(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    create_project(path, ProjectSettings(), now=CREATED)
    save_project(path, full_project(), now=LAST_YEAR)
    with pytest.raises(ProjectFileError, match="already exists"):
        create_project(path, ProjectSettings())
    replaced = create_project(path, ProjectSettings(name="New"), overwrite=True)
    assert open_project(path) == replaced


@pytest.mark.parametrize(
    ("settings", "loc", "message"),
    [
        ({"bs8110": {"fcu_MPa": 60}}, "fcu_MPa", "fcu must be 20 to 50 N/mm² (practice range)"),
        ({"bs8110": {"fyv_MPa": 500}}, "fyv_MPa", "fyv must be 250 or 460 N/mm² (practice range)"),
        ({"ec2": {"fck_MPa": 12}}, "fck_MPa", "fck must be 16 to 50 N/mm²"),
        ({"ec2": {"fywk_MPa": 650}}, "fywk_MPa", "fywk must be 400 to 600 N/mm² (practice range)"),
        ({"ec2": {"delta_c_dev_mm": 20}}, "delta_c_dev_mm", "Δcdev must be 0 to 15 mm"),
    ],
)
def test_out_of_range_settings_give_a_clear_422_message(
    client: TestClient, tmp_path: Path, settings: dict[str, Any], loc: str, message: str
) -> None:
    open_full(client, tmp_path)
    response = post(client, "settings", {"settings": settings})
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"][-1] == loc
    assert message in error["msg"]
