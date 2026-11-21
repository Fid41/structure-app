"""The project length unit only changes how lengths are entered and shown (unit 3.5g-3,
founder): stored mm never change. A full project switched to m and back is identical."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.io.project_store import create_project, open_project, save_project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

HEADERS = {TOKEN_HEADER: "t"}


def post(client: TestClient, route: str, body: dict[str, Any] | None = None) -> Any:
    response = client.post(f"/api/v1/{route}", json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def without(project: dict[str, Any], *keys: str) -> dict[str, Any]:
    """The project apart from `meta` (save times) and the given settings keys."""
    settings = {k: v for k, v in project["settings"].items() if k not in keys}
    return {**{k: v for k, v in project.items() if k != "meta"}, "settings": settings}


def test_m_and_back_to_mm_leaves_the_model_identical(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    create_project(path, ProjectSettings(), now=CREATED)
    save_project(path, full_project(), now=CREATED)
    client = TestClient(create_app("t"))
    before = post(client, "project/open", {"path": str(path)})["project"]
    assert before["settings"]["length_unit"] == "mm"

    in_m = post(
        client, "project/settings", {"settings": {**before["settings"], "length_unit": "m"}}
    )
    assert in_m["marked_out_of_date"] == 0  # not part of the design basis
    assert in_m["project"]["settings"]["length_unit"] == "m"
    # Every stored length (grids, nodes, storeys, elements, loads) is unchanged.
    assert without(in_m["project"], "length_unit") == without(before, "length_unit")

    back = post(client, "project/settings", {"settings": {**before["settings"]}})
    assert without(back["project"]) == without(before)
    # Saved and reopened: the same model.
    post(client, "project/save")
    assert without(open_project(path).model_dump(mode="json")) == without(before)
    # Each change is one undo step.
    assert back["history"]["undo_label"] == "Change settings"
    undone = post(client, "undo")
    assert undone["project"]["settings"]["length_unit"] == "m"
