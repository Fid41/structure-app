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
    # While open: the file, its lock and its snapshots (spec 08 step 2).
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "job.mtsd",
        "job.mtsd.backups",
        "job.mtsd.lock",
    ]
    assert post(client, "close").json() == {"closed": True}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["job.mtsd", "job.mtsd.backups"]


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
        (
            "open",
            "notes.mtsd",
            b"plain text",
            "notes.mtsd is not a project file; no valid backup was found",
        ),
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


# --- spec 08 step 2: lock, recovery, backup fallback -------------------------------


def test_open_in_another_window_is_409(tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)
    first, second = TestClient(create_app(TOKEN)), TestClient(create_app(TOKEN))
    assert post(first, "open", {"path": str(path)}).status_code == 200
    response = post(second, "open", {"path": str(path)})
    assert response.status_code == 409
    assert response.json()["detail"] == "job.mtsd is already open in another window"


def test_recovery_reports_lock_and_snapshots(client: TestClient, tmp_path: Path) -> None:
    path, _ = full_file(tmp_path)

    def recovery() -> Any:
        return client.get("/api/v1/project/recovery", params={"path": str(path)}, headers=HEADERS)

    assert recovery().json() == {"lock": "none", "backups": []}
    post(client, "open", {"path": str(path)})
    body = recovery().json()
    assert body["lock"] == "in_use"
    assert len(body["backups"]) == 1
    assert body["backups"][0]["name"].startswith("job-")
    assert datetime.fromisoformat(body["backups"][0]["saved_at"]).tzinfo is not None


@pytest.mark.parametrize(
    ("path", "message"),
    [("relative.mtsd", "path must be absolute"), ("ABS/job.txt", "must end in .mtsd")],
)
def test_recovery_rejects_bad_paths(
    client: TestClient, tmp_path: Path, path: str, message: str
) -> None:
    path = path.replace("ABS", str(tmp_path))
    response = client.get("/api/v1/project/recovery", params={"path": path}, headers=HEADERS)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_damaged_file_opens_from_backup_with_notice(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    post(client, "open", {"path": str(path)})  # snapshot on open
    post(client, "close")
    path.write_bytes(b"garbage")
    response = post(client, "open", {"path": str(path)})
    assert response.status_code == 200
    body = response.json()
    assert Project.model_validate(body["project"]) == on_disk
    assert body["notice"].startswith("job.mtsd could not be read")
    assert "Opened the backup from" in body["notice"]
    saved = post(client, "save")  # replaces the damaged file
    assert saved.status_code == 200
    assert saved.json()["notice"] is None


def test_recover_endpoint(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    post(client, "close")
    response = post(client, "recover", {"path": str(path)})
    assert response.status_code == 200
    assert Project.model_validate(response.json()["project"]).settings == on_disk.settings
    assert response.json()["notice"].startswith("Recovered the snapshot from")
    post(client, "close")
    missing = post(client, "recover", {"path": str(path), "backup": "nope.mtsd"})
    assert missing.status_code == 422
    assert missing.json()["detail"] == "job.mtsd: no backup named nope.mtsd"


def test_recovery_routes_need_the_token(client: TestClient, tmp_path: Path) -> None:
    path = str(tmp_path / "x.mtsd")
    assert client.get("/api/v1/project/recovery", params={"path": path}).status_code == 401
    assert client.post("/api/v1/project/recover", json={"path": path}).status_code == 401


def session_of(client: TestClient) -> Any:
    return client.app.state.project_session  # type: ignore[attr-defined]


def test_status_endpoint(client: TestClient, tmp_path: Path) -> None:
    def status() -> Any:
        return client.get("/api/v1/project/status", headers=HEADERS).json()

    assert status() == {"state": "closed", "saved_at": None, "message": None}
    path, on_disk = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    body = status()
    assert body["state"] == "saved"
    assert datetime.fromisoformat(body["saved_at"]) == on_disk.meta.modified
    session = session_of(client)
    session._autosave.delay_s = 60
    session.edit(on_disk.model_copy(update={"results": ()}))
    assert status()["state"] == "pending"
    post(client, "save")
    assert status()["state"] == "saved"
    assert client.get("/api/v1/project/status").status_code == 401


def test_close_saves_pending_changes(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    session = session_of(client)
    session._autosave.delay_s = 60
    edited = on_disk.model_copy(update={"results": ()})
    session.edit(edited)
    assert post(client, "close").json() == {"closed": True}
    reopened = Project.model_validate(post(client, "open", {"path": str(path)}).json()["project"])
    assert reopened.results == ()


def test_close_that_cannot_save_is_422_and_stays_open(client: TestClient, tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    post(client, "open", {"path": str(path)})
    session = session_of(client)
    session._autosave.delay_s = 60
    session.edit(on_disk)
    path.unlink()
    response = post(client, "close")
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "job.mtsd could not be saved before closing (job.mtsd was not found);"
        " the project is still open"
    )
    status = client.get("/api/v1/project/status", headers=HEADERS).json()
    assert status["state"] == "error"
    assert status["message"] == "Autosave failed: job.mtsd was not found"


def test_server_shutdown_saves_and_releases_the_lock(tmp_path: Path) -> None:
    path, on_disk = full_file(tmp_path)
    with TestClient(create_app(TOKEN)) as client:  # runs the lifespan
        post(client, "open", {"path": str(path)})
        session = session_of(client)
        session._autosave.delay_s = 60
        session.edit(on_disk.model_copy(update={"results": ()}))
    assert not (tmp_path / "job.mtsd.lock").exists()
    assert (
        TestClient(create_app(TOKEN))
        .post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS)
        .json()["project"]["results"]
        == []
    )
