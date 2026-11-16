"""/api/v1/project: create, open, save, close (spec 08 step 1)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.project_store import create_project, save_project
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

TOKEN = "test-token-123"
LAST_YEAR = datetime(2025, 1, 1, tzinfo=UTC)  # before any real save time
HEADERS = {TOKEN_HEADER: TOKEN}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def post(client: TestClient, action: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(f"/api/v1/project/{action}", json=body, headers=HEADERS)


def full_file(tmp_path: Path) -> tuple[Path, Project]:
    path = tmp_path / "job.mtsd"
    create_project(path, ProjectSettings(), now=CREATED)
    return path, save_project(path, full_project(), now=LAST_YEAR)


def test_create_returns_and_opens_the_new_project(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "new.mtsd"
    settings = {"name": "Block A", "code": "EC2", "covers": {"beam_mm": 35}}
    response = post(client, "create", {"path": str(path), "settings": settings})
    assert response.status_code == 200
    body = response.json()
    assert body["path"] == str(path)
    project = Project.model_validate(body["project"])
    assert project.settings.name == "Block A"
    assert project.settings.code == "EC2"
    assert project.settings.covers.beam_mm == 35
    assert project.settings.covers.slab_mm == 25  # practice default kept
    assert path.is_file()


def test_create_with_default_settings(client: TestClient, tmp_path: Path) -> None:
    response = post(client, "create", {"path": str(tmp_path / "new.mtsd")})
    assert response.status_code == 200
    assert Project.model_validate(response.json()["project"]).settings == ProjectSettings()


def test_save_close_open_restores_everything(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    opened = post(client, "open", {"path": str(path)})
    assert opened.status_code == 200
    assert Project.model_validate(opened.json()["project"]) == on_disk

    saved = post(client, "save")
    assert saved.status_code == 200
    saved_project = Project.model_validate(saved.json()["project"])
    assert saved_project.meta.created == on_disk.meta.created
    assert saved_project.meta.modified > on_disk.meta.modified
    assert saved_project.model_copy(update={"meta": on_disk.meta}) == on_disk

    assert post(client, "close").json() == {"closed": True}
    reopened = post(client, "open", {"path": str(path)})
    assert Project.model_validate(reopened.json()["project"]) == saved_project
    assert sorted(p.name for p in tmp_path.iterdir()) == ["job.mtsd"]


def test_close_without_a_project(client: TestClient) -> None:
    assert post(client, "close").json() == {"closed": False}


def test_save_without_a_project_is_409(client: TestClient) -> None:
    response = post(client, "save")
    assert response.status_code == 409
    assert response.json()["detail"] == "no project is open"


@pytest.mark.parametrize("action", ["create", "open"])
def test_second_project_needs_close_first(client: TestClient, tmp_path: Path, action: str) -> None:
    path, _ = full_file(tmp_path)
    assert post(client, "open", {"path": str(path)}).status_code == 200
    other = tmp_path / "other.mtsd"
    if action == "open":
        create_project(other, ProjectSettings())
    response = post(client, action, {"path": str(other)})
    assert response.status_code == 409
    assert response.json()["detail"] == "a project is already open (job.mtsd); close it first"
    assert post(client, "close").json() == {"closed": True}
    assert post(client, action, {"path": str(other)}).status_code == 200


@pytest.mark.parametrize(
    ("action", "name", "setup", "message"),
    [
        ("open", "missing.mtsd", None, "missing.mtsd was not found"),
        ("open", "notes.mtsd", b"plain text", "notes.mtsd is not a project file"),
        ("open", "job.sqlite", b"", "job.sqlite: project files must end in .mtsd"),
        ("create", "job.txt", None, "job.txt: project files must end in .mtsd"),
        ("create", "exists.mtsd", b"keep", "exists.mtsd already exists"),
    ],
)
def test_file_problems_are_422_with_the_message(
    client: TestClient,
    tmp_path: Path,
    action: str,
    name: str,
    setup: bytes | None,
    message: str,
) -> None:
    path = tmp_path / name
    if setup is not None:
        path.write_bytes(setup)
    response = post(client, action, {"path": str(path)})
    assert response.status_code == 422
    assert response.json()["detail"] == message
    assert post(client, "save").status_code == 409  # nothing was opened


def test_failed_save_is_422_and_keeps_the_project_open(client: TestClient, tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    path.unlink()
    response = post(client, "save")
    assert response.status_code == 422
    assert response.json()["detail"] == "job.mtsd was not found"
    assert post(client, "close").json() == {"closed": True}


@pytest.mark.parametrize(
    "body",
    [
        {"path": "relative/job.mtsd"},
        {"path": ""},
        {},
        {"path": "/abs/job.mtsd", "extra": 1},
        {"path": "/abs/job.mtsd", "settings": {"code": "ACI"}},
        {"path": "/abs/job.mtsd", "settings": {"covers": {"beam_mm": 0}}},
    ],
)
def test_invalid_requests_are_422(client: TestClient, tmp_path: Path, body: dict[str, Any]) -> None:
    if body.get("path", "").startswith("/abs/"):
        body = {**body, "path": str(tmp_path / "job.mtsd")}
    response = post(client, "create", body)
    assert response.status_code == 422
    assert not (tmp_path / "job.mtsd").exists()


def test_each_app_has_its_own_session(tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)
    first, second = TestClient(create_app(TOKEN)), TestClient(create_app(TOKEN))
    assert post(first, "open", {"path": str(path)}).status_code == 200
    assert post(second, "save").status_code == 409


@pytest.mark.parametrize("action", ["create", "open", "save", "close"])
def test_token_required(client: TestClient, tmp_path: Path, action: str) -> None:
    response = client.post(f"/api/v1/project/{action}", json={"path": str(tmp_path / "x.mtsd")})
    assert response.status_code == 401
    assert not (tmp_path / "x.mtsd").exists()


def test_routes_are_in_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    for action in ("create", "open", "save", "close"):
        assert f"/api/v1/project/{action}" in paths
