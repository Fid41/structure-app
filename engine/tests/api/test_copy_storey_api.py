"""copy_storey through the API (spec 10 step 5): the dry run changes nothing and reports the
same as the real copy, one undo step, save and reopen, refusals. A copy that fails the full
model check is refused as a whole with the reason, and nothing changes (founder)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.history import model_state
from engine.model import copy_storey as copy_module

from .test_commands import call, command, open_with_grid, project_of
from .test_project import TOKEN, post


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    call(client, "POST", "project/storeys", {"name": "Second", "height": 3000})
    # Ground (S1): columns at the four corners, beams round the bay and its slab.
    for x, y in ((0, 0), (6000, 0), (6000, 4500), (0, 4500)):
        command(client, {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"})
    for a, b in (("N1", "N2"), ("N2", "N3"), ("N3", "N4"), ("N4", "N1")):
        command(
            client,
            {"type": "add_beam", "storey_id": "S1", "start": {"node": a}, "end": {"node": b}},
        )
    command(client, {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 3000, "y_mm": 2000}})
    return client


def copy(client: TestClient, *targets: str, dry_run: bool = False, status: int = 200) -> Any:
    body = {"type": "copy_storey", "source": "S1", "targets": list(targets), "dry_run": dry_run}
    return command(client, body, status)


def current(client: TestClient) -> Any:
    return call(client, "GET", "project/grids-storeys")


def test_dry_run_reports_and_changes_nothing(client: TestClient) -> None:
    before = current(client)
    preview = copy(client, "S2", "S3", dry_run=True)
    report = preview["copy_report"]
    assert report["summary_text"] == "18 copied"
    assert [c["storey_id"] for c in report["copied"]].count("S2") == 9
    assert current(client)["project"] == before["project"]
    assert preview["history"] == before["history"]  # not recorded


def test_copy_is_one_undo_step_with_the_dry_run_report(client: TestClient) -> None:
    preview = copy(client, "S3", "S2", dry_run=True)["copy_report"]
    done = copy(client, "S3", "S2")
    assert done["copy_report"] == preview
    assert done["history"]["undo_label"] == "Copy Ground to First, Second (18 elements)"
    assert done["created"] == [c["id"] for c in preview["copied"]]
    project = project_of(done)
    columns = [e for e in project.elements if e.kind == "column"]
    assert sorted({c.node for c in columns}) == ["N1", "N2", "N3", "N4"]  # stacked
    slabs = [e for e in done["view"]["slabs"]]
    assert [(s["storey_id"], s["polygon"] is not None) for s in slabs] == [
        ("S1", True),
        ("S2", True),
        ("S3", True),
    ]
    undone = call(client, "POST", "undo")
    assert len(project_of(undone).elements) == 9
    redone = call(client, "POST", "redo")
    assert model_state(project_of(redone)) == model_state(project)


def test_copy_again_skips_everything_and_is_not_recorded(client: TestClient) -> None:
    copy(client, "S2")
    again = copy(client, "S2")
    assert again["copy_report"]["summary_text"] == "0 copied, 9 skipped: already there"
    assert again["copy_report"]["skipped"][0] == {
        "source_id": "C1",
        "storey_id": "S2",
        "reason": "already there",
        "detail": "already there",
    }
    assert again["history"]["undo_label"] == "Copy Ground to First (9 elements)"


def test_copied_storey_saves_and_reopens(client: TestClient, tmp_path: Path) -> None:
    done = copy(client, "S2", "S3")
    assert post(client, "close").status_code == 200
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    assert model_state(project_of(current(client))) == model_state(project_of(done))


@pytest.mark.parametrize(
    ("targets", "status", "detail"),
    [
        (["S1"], 422, "a storey cannot be copied onto itself"),
        (["S2", "S2"], 422, "each target storey may be listed once"),
        (["S9"], 404, "no storey S9"),
    ],
)
def test_bad_targets_are_refused(
    client: TestClient, targets: list[str], status: int, detail: str
) -> None:
    before = current(client)
    assert copy(client, *targets, status=status)["detail"] == detail
    assert current(client)["project"] == before["project"]


def test_no_targets_is_a_validation_error(client: TestClient) -> None:
    command(client, {"type": "copy_storey", "source": "S1", "targets": []}, 422)


def test_a_copy_failing_the_full_model_check_is_refused_and_changes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On First, a beam along B1's line from A/1 to (3000, 0). With the copy's overlap
    # check switched off, B1 would be copied over it: the full model check catches it.
    command(
        client,
        {
            "type": "add_beam",
            "storey_id": "S2",
            "start": {"node": "N1"},
            "end": {"x_mm": 3000, "y_mm": 0},
        },
    )
    monkeypatch.setattr(copy_module, "_overlap", lambda *_: False)
    before = current(client)
    detail = copy(client, "S2", status=422)["detail"]
    assert "overlaps B5 on storey S2 (collinear beams sharing a length)" in detail
    after = current(client)
    assert after["project"] == before["project"]
    assert after["history"] == before["history"]
    # Also for a dry run: the preview of a copy that cannot be made is refused.
    assert "overlaps B5" in copy(client, "S2", dry_run=True, status=422)["detail"]
