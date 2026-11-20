"""POST /api/v1/project/save-as (unit 3.5g-1, founder)."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.lock import lock_path
from engine.io.project_store import create_project, open_project, save_project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

TOKEN = "t"
HEADERS = {TOKEN_HEADER: TOKEN}


def post(client: TestClient, action: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(f"/api/v1/project/{action}", json=body, headers=HEADERS)


def project_file(path: Path) -> Path:
    create_project(path, ProjectSettings(), now=CREATED)
    save_project(path, full_project(), now=CREATED)
    return path


def test_save_as_continues_in_the_new_file(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    old = project_file(tmp_path / "job.mtsd")
    assert post(client, "open", {"path": str(old)}).status_code == 200
    new = tmp_path / "copy.mtsd"
    response = post(client, "save-as", {"path": str(new)})
    assert response.status_code == 200
    body = response.json()
    assert body["path"] == str(new)
    assert open_project(new).model_dump(mode="json") == body["project"]
    assert lock_path(new).exists() and not lock_path(old).exists()
    # Later saves and the status follow the new file.
    current = client.get("/api/v1/project/current", headers=HEADERS).json()
    assert current["path"] == str(new)
    assert post(client, "save").json()["path"] == str(new)
    assert post(client, "close").json() == {"closed": True}
    assert not lock_path(new).exists()


def test_existing_file_is_422_without_overwrite(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    old = project_file(tmp_path / "job.mtsd")
    taken = project_file(tmp_path / "taken.mtsd")
    post(client, "open", {"path": str(old)})
    response = post(client, "save-as", {"path": str(taken)})
    assert (response.status_code, response.json()["detail"]) == (422, "taken.mtsd already exists")
    replaced = post(client, "save-as", {"path": str(taken), "overwrite": True})
    assert replaced.status_code == 200 and replaced.json()["path"] == str(taken)


def test_file_open_in_another_window_is_409(tmp_path: Path) -> None:
    first, second = TestClient(create_app(TOKEN)), TestClient(create_app(TOKEN))
    other = project_file(tmp_path / "other.mtsd")
    old = project_file(tmp_path / "job.mtsd")
    post(first, "open", {"path": str(other)})
    post(second, "open", {"path": str(old)})
    response = post(second, "save-as", {"path": str(other), "overwrite": True})
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "other.mtsd is open in another window; close it there before replacing it"
    )
    assert second.get("/api/v1/project/current", headers=HEADERS).json()["path"] == str(old)


def test_no_project_bad_paths_and_token(tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    assert post(client, "save-as", {"path": str(tmp_path / "copy.mtsd")}).status_code == 409
    post(client, "open", {"path": str(project_file(tmp_path / "job.mtsd"))})
    for body in ({"path": "relative.mtsd"}, {"path": str(tmp_path / "copy.txt")}, {}):
        assert post(client, "save-as", body).status_code == 422
    unauthorised = client.post("/api/v1/project/save-as", json={"path": str(tmp_path / "x.mtsd")})
    assert unauthorised.status_code == 401
    assert "/api/v1/project/save-as" in client.get("/openapi.json", headers=HEADERS).json()["paths"]
