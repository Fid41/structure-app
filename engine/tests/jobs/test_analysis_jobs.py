"""Analysis jobs in a child process (spec 17 step 2b-2), on the 4-storey building with pads.

Child processes and their timing: run in the serial pass.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from analysis.test_dependencies import column, with_pads
from analysis.test_run_results import HEADERS, TOKEN, opened, saved
from engine.api import create_app
from engine.io.session import AnalysisBlockedError, ProjectSession, SessionStateError
from engine.jobs.runner import AnalysisJobs, JobBusyError, JobStatus, summary
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.project import Project
from engine.validation.rules import validate
from fixtures.building_4storey import build
from jobs.analysis_children import crashing_child, failing_child, held_child
from jobs.broken_pipe import break_pipes_of
from loads.test_self_weight import beam, empty, ok

pytestmark = pytest.mark.timing

WAIT_s = 60.0
ENGINE_SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.fixture(scope="module")
def building() -> Project:
    return with_pads(build())


def finished(jobs: AnalysisJobs, job: JobStatus) -> JobStatus:
    status = jobs.join(job.id, WAIT_s)
    assert status is not None and status.state != "running", status
    return status


def test_analyse_stores_every_element(building: Project, tmp_path: Path) -> None:
    session = opened(saved(tmp_path, building))
    status = finished(session.analysis_jobs, session.start_analysis("analyse"))
    assert (status.state, status.kind, status.written) == (
        "done",
        "analyse",
        len(building.elements),
    )
    assert status.done == status.total == len(building.storeys) + 1
    warnings = validate(building).warning_count
    assert status.message == summary(len(building.elements), warnings)
    results = session.current().project.results
    assert {r.status for r in results} == {"not_designed"}
    assert all(session.trace(e.id) is not None for e in building.elements)
    session.close()


def test_the_model_check_gates_the_analysis(tmp_path: Path) -> None:
    broken = beam(ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1")), 0, 0, 6000, 0)
    session = opened(saved(tmp_path, broken))
    with pytest.raises(AnalysisBlockedError, match=r"the model has 1 error; fix them"):
        session.start_analysis("analyse")
    session.close()


def test_one_job_at_a_time_and_cancel_kills_the_child(building: Project, tmp_path: Path) -> None:
    session = opened(saved(tmp_path, building))
    session.analysis_jobs = AnalysisJobs(session._store_job, held_child)
    job = session.start_analysis("analyse")
    with pytest.raises(JobBusyError, match="already running"):
        session.start_analysis("analyse")
    process = session.analysis_jobs._jobs[job.id].process
    cancelled = session.analysis_jobs.cancel(job.id)
    assert cancelled is not None and cancelled.state == "cancelled"
    assert not process.is_alive()
    assert session.current().project.results == ()  # nothing stored
    session.close()


def test_cancel_after_an_earlier_run_keeps_its_results(building: Project, tmp_path: Path) -> None:
    # an analysis is all or nothing: a cancelled run stores nothing and the results (and
    # traces) of the earlier run stay as they were
    session = opened(saved(tmp_path, building))
    finished(session.analysis_jobs, session.start_analysis("analyse"))
    before = session.current().project.results
    traces = {r.element_id: session.trace(r.element_id) for r in before}
    assert before and all(t is not None for t in traces.values())
    session.analysis_jobs = AnalysisJobs(session._store_job, held_child)
    job = session.start_analysis("analyse")
    cancelled = session.analysis_jobs.cancel(job.id)
    assert cancelled is not None and cancelled.state == "cancelled"
    assert session.current().project.results == before
    assert {r.element_id: session.trace(r.element_id) for r in before} == traces
    session.close()


def test_design_job_designs_the_beams_and_stores_the_analysis(
    building: Project, tmp_path: Path
) -> None:
    session = opened(saved(tmp_path, building))
    status = finished(session.analysis_jobs, session.start_analysis("design"))
    assert (status.kind, status.state) == ("design", "done")
    assert status.message.startswith("Designed ")
    results = {r.element_id: r for r in session.current().project.results}
    beams = [e.id for e in building.elements if e.kind == "beam"]
    assert {results[b].status for b in beams} == {"pass"}  # two layers at B3's support B
    assert {results[b].run_status for b in beams} == {"pass"}
    design = results[beams[0]].data["design"]
    assert isinstance(design, dict) and design["sections"]
    trace = session.trace(beams[0])
    assert trace is not None
    # the columns are designed too (spec 20 step 2a) and keep their analysis data alongside
    c = column(building, 0, 0)
    assert results[c].status in ("pass", "fail") and "base" in results[c].data
    column_design = results[c].data["design"]
    assert isinstance(column_design, dict) and column_design["storeys"]
    # a re-run after a design designs again
    session.apply("Edit", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    rerun = finished(session.analysis_jobs, session.start_analysis("rerun_stale"))
    assert rerun.message.startswith("Designed ")
    after = {r.element_id: r.status for r in session.current().project.results}
    assert {after[b] for b in beams} == {"pass"}
    session.close()


def test_closing_the_project_kills_a_running_job(building: Project, tmp_path: Path) -> None:
    session = opened(saved(tmp_path, building))
    session.analysis_jobs = AnalysisJobs(session._store_job, held_child)
    job = session.start_analysis("analyse")
    process = session.analysis_jobs._jobs[job.id].process
    session.close()
    assert not process.is_alive()


@pytest.mark.parametrize(
    ("child", "error"),
    [
        (crashing_child, "the analysis stopped unexpectedly (exit code 3)"),
        (failing_child, "B1: end at N2 is not supported by a column, wall or beam"),
    ],
)
def test_a_failed_child_fails_the_job(
    building: Project, tmp_path: Path, child: object, error: str
) -> None:
    session = opened(saved(tmp_path, building))
    session.analysis_jobs = AnalysisJobs(session._store_job, child)  # type: ignore[arg-type]
    status = finished(session.analysis_jobs, session.start_analysis("analyse"))
    assert (status.state, status.error) == ("failed", error)
    assert session.current().project.results == ()
    session.close()


def test_a_child_killed_mid_run_fails_the_job_with_its_exit_code(
    building: Project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Killed just before the parent's next poll (a broken pipe on Windows): the job ends
    failed with the child's exit code, never raises in the monitor or hangs."""
    session = opened(saved(tmp_path, building))
    jobs = AnalysisJobs(session._store_job, held_child)
    break_pipes_of(monkeypatch, jobs)
    session.analysis_jobs = jobs
    job = session.start_analysis("analyse")
    end = time.monotonic() + WAIT_s
    while (status := jobs.status(job.id)) is None or status.total != 2:
        assert time.monotonic() < end, "no progress from the child"
        time.sleep(0.01)
    process = jobs._jobs[job.id].process
    process.kill()
    process.join(WAIT_s)
    status = finished(jobs, job)
    assert (status.state, status.error) == (
        "failed",
        f"the analysis stopped unexpectedly (exit code {process.exitcode})",
    )
    assert session.current().project.results == ()
    session.close()


def test_rerun_stores_only_the_stale_elements(building: Project, tmp_path: Path) -> None:
    session = opened(saved(tmp_path, building))
    finished(session.analysis_jobs, session.start_analysis("analyse"))
    with pytest.raises(SessionStateError, match="nothing is out of date"):
        session.start_analysis("rerun_stale")
    before = {r.element_id: r for r in session.current().project.results}
    c = column(building, 0, 0)
    session.apply("Edit", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    stale = {r.element_id for r in session.current().project.results if r.status == "out_of_date"}
    assert c in stale
    status = finished(session.analysis_jobs, session.start_analysis("rerun_stale"))
    assert (status.kind, status.written) == ("rerun_stale", len(stale))
    after = {r.element_id: r for r in session.current().project.results}
    assert {k for k in after if after[k] != before[k]} == stale
    assert {r.status for r in after.values()} == {"not_designed"}
    session.close()


def test_an_edit_while_the_job_runs_is_out_of_date_after_it(
    building: Project, tmp_path: Path
) -> None:
    session = opened(saved(tmp_path, building))
    job = session.start_analysis("analyse")  # the job analyses the project as it was
    c = column(building, 0, 0)
    session.apply("Edit", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    finished(session.analysis_jobs, job)
    status = {r.element_id: r.status for r in session.current().project.results}
    assert status[c] == "out_of_date"
    assert status[column(building, 6000, 4500)] == "not_designed"
    session.close()


def test_jobs_api(building: Project, tmp_path: Path) -> None:
    client = TestClient(create_app(TOKEN))
    assert client.post("/api/v1/jobs/analyse", headers=HEADERS).status_code == 409  # no project
    path = saved(tmp_path, building)
    assert (
        client.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).status_code
        == 200
    )
    started = client.post("/api/v1/jobs/analyse", headers=HEADERS)
    assert started.status_code == 200
    job = started.json()
    assert (job["kind"], job["state"]) == ("analyse", "running")
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    finished(session.analysis_jobs, JobStatus(job["id"], "analyse", "running"))
    done = client.get(f"/api/v1/jobs/{job['id']}", headers=HEADERS).json()
    assert (done["state"], done["written"], done["error"]) == ("done", len(building.elements), None)
    rerun = client.post("/api/v1/jobs/rerun-stale", headers=HEADERS)
    assert (rerun.status_code, rerun.json()["detail"]) == (409, "nothing is out of date")
    design = client.post("/api/v1/jobs/design", headers=HEADERS).json()
    assert (design["kind"], design["state"]) == ("design", "running")
    designed = finished(session.analysis_jobs, JobStatus(design["id"], "design", "running"))
    assert designed.state == "done" and designed.message.startswith("Designed ")
    assert client.get("/api/v1/jobs/J99", headers=HEADERS).status_code == 404
    assert client.post("/api/v1/jobs/J99/cancel", headers=HEADERS).status_code == 404
    assert client.get(f"/api/v1/jobs/{job['id']}").status_code == 401
    paths = client.get("/openapi.json", headers=HEADERS).json()["paths"]
    routes = {"/api/v1/jobs/analyse", "/api/v1/jobs/design", "/api/v1/jobs/rerun-stale"}
    assert routes | {"/api/v1/jobs/{job_id}"} <= set(paths)
    client.post("/api/v1/project/close", headers=HEADERS)


def test_the_gate_is_422_in_the_api(tmp_path: Path) -> None:
    broken = beam(ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1")), 0, 0, 6000, 0)
    client = TestClient(create_app(TOKEN))
    client.post(
        "/api/v1/project/open", json={"path": str(saved(tmp_path, broken))}, headers=HEADERS
    )
    refused = client.post("/api/v1/jobs/analyse", headers=HEADERS)
    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("the model has 1 error")
    client.post("/api/v1/project/close", headers=HEADERS)


@pytest.mark.parametrize("child", ["analysis_child", "notes_child"])
def test_the_child_only_analyses(child: str) -> None:
    """A child's module imports nothing that reaches the session, file store, API or runner
    (the Structural Notes child too, spec 24 step 24a-2)."""
    code = (
        f"import sys; import engine.jobs.{child}; "
        "print(','.join(sorted(m for m in sys.modules if m.startswith('engine'))))"
    )
    env = {**os.environ, "PYTHONPATH": str(ENGINE_SRC)}
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True
    ).stdout.strip()
    modules = set(out.split(","))
    assert f"engine.jobs.{child}" in modules
    for forbidden in (
        "engine.io.session",
        "engine.io.project_store",
        "engine.api",
        "engine.jobs.runner",
    ):
        assert not any(m == forbidden or m.startswith(forbidden + ".") for m in modules), out


def test_summary_line_names_a_design() -> None:
    assert summary(48, 1, design=True) == "Designed 48 elements · 1 warning"


def test_summary_line() -> None:
    assert summary(412, 3) == "Analysed 412 elements · 3 warnings"
    assert summary(1, 1) == "Analysed 1 element · 1 warning"
    assert summary(73, 0) == "Analysed 73 elements"
