"""Inspect jobs through the API (spec 11 step 2a-2): start (202), status, cancel, failed
parses, other requests answering while a parse is held, engine shutdown killing the child."""

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.io.lock import pid_running
from engine.io.session import ProjectSession
from engine.io.underlay_jobs import InspectJobs
from project_files.underlay_children import held_child, release_file

from .test_commands import call, open_with_grid
from .test_project import TOKEN
from .test_underlays import finished_job
from .underlay_samples import write_plan_dxf

# Timing-sensitive (timers, child processes, time bounds): run in the serial pass.
pytestmark = pytest.mark.timing

QUICK_s = 1.0


def session_of(client: TestClient) -> ProjectSession:
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    return session


def hold_parses(client: TestClient) -> None:
    session = session_of(client)
    session.inspect_jobs = InspectJobs(session.inspections, target=held_child)


def start(client: TestClient, path: Path) -> Any:
    return call(client, "POST", "project/underlays/inspect", {"path": str(path)}, 202)


def until_reading(client: TestClient, job_id: str) -> Any:
    end = time.monotonic() + 30
    while True:
        job = call(client, "GET", f"project/underlays/inspect/{job_id}")
        if job["phase"] == "reading" or job["state"] != "running":
            return job
        assert time.monotonic() < end
        time.sleep(0.01)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return client


@pytest.fixture
def dxf(tmp_path: Path) -> Path:
    return write_plan_dxf(tmp_path / "plan.dxf")


def test_start_poll_and_result(client: TestClient, dxf: Path) -> None:
    started = start(client, dxf)
    assert {k: started[k] for k in ("job_id", "file_name", "source_path", "state")} == {
        "job_id": "J1",
        "file_name": "plan.dxf",
        "source_path": str(dxf),
        "state": "running",
    }
    assert started["phase"] in ("starting", "reading", "processing")
    done = finished_job(client, started)
    assert (done["state"], done["phase"], done["error"]) == ("done", None, None)
    assert done["entities_processed"] == 4
    assert done["inspection"]["inspection_id"] == "I1" and done["inspection"]["units"] == "mm"


def test_a_failed_parse_is_a_failed_job(client: TestClient, tmp_path: Path) -> None:
    notes = tmp_path / "notes.dxf"
    notes.write_text("Shopping list\nmilk\n", encoding="utf-8")
    failed = finished_job(client, start(client, notes))
    assert failed["state"] == "failed" and failed["inspection"] is None
    assert failed["error"].startswith("notes.dxf is not a readable DXF file")


def test_other_requests_answer_while_a_parse_is_held(client: TestClient, dxf: Path) -> None:
    hold_parses(client)
    job = until_reading(client, start(client, dxf)["job_id"])
    assert job["state"] == "running"
    for route in ("project/status", "project/grids-storeys", "project/current"):
        began = time.perf_counter()
        call(client, "GET", route)
        assert time.perf_counter() - began < QUICK_s, route
    pid = session_of(client).inspect_jobs.child_pid(job["job_id"])
    assert pid is not None and pid_running(pid)
    cancelled = call(client, "POST", f"project/underlays/inspect/{job['job_id']}/cancel")
    assert (cancelled["state"], cancelled["phase"]) == ("cancelled", None)
    assert not pid_running(pid)
    assert call(client, "GET", f"project/underlays/inspect/{job['job_id']}")["state"] == (
        "cancelled"
    )


def test_a_new_inspect_cancels_the_running_one(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    hold_parses(client)
    first = until_reading(client, start(client, dxf)["job_id"])
    other = write_plan_dxf(tmp_path / "other.dxf")
    second = start(client, other)
    assert call(client, "GET", f"project/underlays/inspect/{first['job_id']}")["state"] == (
        "cancelled"
    )
    release_file(other).touch()
    assert finished_job(client, second)["state"] == "done"


def test_engine_shutdown_kills_the_child(tmp_path: Path, dxf: Path) -> None:
    with TestClient(create_app(TOKEN)) as client:
        open_with_grid(client, tmp_path / "job.mtsd")
        hold_parses(client)
        job = until_reading(client, start(client, dxf)["job_id"])
        pid = session_of(client).inspect_jobs.child_pid(job["job_id"])
        assert pid is not None and pid_running(pid)
    assert not pid_running(pid)  # the lifespan shutdown closed the project


def test_unknown_jobs(client: TestClient) -> None:
    assert call(client, "GET", "project/underlays/inspect/J9", None, 404)["detail"] == (
        "no inspect job J9"
    )
    call(client, "POST", "project/underlays/inspect/J9/cancel", None, 404)


def test_job_routes_need_a_project_and_the_token() -> None:
    client = TestClient(create_app(TOKEN))
    call(client, "GET", "project/underlays/inspect/J1", None, 409)
    call(client, "POST", "project/underlays/inspect/J1/cancel", None, 409)
    for method, route in (
        ("GET", "project/underlays/inspect/J1"),
        ("POST", "project/underlays/inspect/J1/cancel"),
    ):
        assert client.request(method, f"/api/v1/{route}").status_code == 401
