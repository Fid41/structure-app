"""Stored results and calc traces of an analysis run (spec 17 step 2b-1).

The 4-storey building (`fixtures/building_4storey.py`) with a soil and a pad under each of
its 9 columns; totals are the takedown's (checked against the hand takedown there).
"""

import sqlite3
import time
import zlib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from analysis.test_dependencies import column, pad, with_pads
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import analysis_output
from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.codes import get_code
from engine.io.migrations import MIGRATIONS
from engine.io.project_store import create_project, read_traces, save_project
from engine.io.session import ProjectSession
from engine.io.traces import decode_trace
from engine.model import commands as cmd
from engine.model.project import Project
from fixtures.building_4storey import build
from loads.test_self_weight import ok
from model.sample import CREATED
from project_files.test_session import Clock

BS = get_code("BS8110")
TOKEN = "trace-token"
HEADERS = {TOKEN_HEADER: TOKEN}


@pytest.fixture(scope="module")
def building() -> Project:
    return with_pads(build())


def saved(tmp_path: Path, project: Project, migrations: Any = MIGRATIONS) -> Path:
    path = tmp_path / "job.mtsd"
    create_project(path, project.settings, CREATED, migrations)
    save_project(path, project, CREATED, migrations)
    return path


def opened(path: Path) -> ProjectSession:
    session = ProjectSession(clock=Clock(), autosave_delay_s=3600, autosave_max_wait_s=3600)
    session.open(path)
    return session


def test_every_element_gets_an_analysed_result(building: Project) -> None:
    output = analysis_output(building, BS)
    hashes = input_hashes(building)
    assert {r.element_id for r in output.results} == {e.id for e in building.elements}
    for r in output.results:
        assert (r.status, r.run_status, r.input_hash) == (
            "not_designed",
            "not_designed",
            hashes[r.element_id],
        )
        assert output.steps[r.element_id], r.element_id
    data = {r.element_id: r.data for r in output.results}
    internal = data[column(building, 6000, 4500)]
    assert internal["kind"] == "column"
    sections: Any = internal["sections"]
    assert [s["storey_id"] for s in sections] == ["L4", "L3", "L2", "L1"]
    base: Any = internal["base"]
    # hand takedown (test_takedown.py): internal base 834.44 / 291.82 / 238.76 kN
    assert (base["gk_kN"], base["qk_kN"], base["qk_reduced_kN"]) == pytest.approx(
        (834.4403, 291.8156, 238.7582), rel=0.02
    )
    assert base["floors"] == ["L3", "L2", "L1"]
    assert {s["load_type"] for s in base["by_source"]} == {
        "dead",
        "superimposed_dead",
        "imposed",
        "roof_imposed",
    }
    footing: Any = data[pad(building, column(building, 6000, 4500))]
    assert (footing["kind"], footing["gk_kN"]) == ("foundation", base["gk_kN"])
    beams = [e.id for e in building.elements if e.kind == "beam"]
    first: Any = data[beams[0]]
    assert first["kind"] == "beam" and len(first["reactions"]) == 3
    slab: Any = next(d for d in data.values() if d["kind"] == "slab")
    assert (slab["method"], slab["lx_mm"], slab["ly_mm"], slab["area_m2"]) == (
        "two_way",
        4500,
        6000,
        pytest.approx(27.0),
    )


def test_traces_save_and_reopen_with_their_hash(building: Project, tmp_path: Path) -> None:
    session = opened(saved(tmp_path, building))
    output = analysis_output(building, BS)
    written = session.apply_run(output)
    assert set(written) == {e.id for e in building.elements}
    session.save()
    stored = read_traces(tmp_path / "job.mtsd")
    assert set(stored) == set(written)
    c = column(building, 0, 0)
    assert stored[c].input_hash == output.hashes[c]
    steps = decode_trace(stored[c])
    assert len(steps) == len(output.steps[c])
    assert steps[0]["id"] == output.steps[c][0].id  # type: ignore[index, call-overload]
    session.close()
    again = opened(tmp_path / "job.mtsd")
    trace = again.trace(c)
    assert trace is not None and trace.input_hash == output.hashes[c]
    assert {r.element_id: r.run_status for r in again.current().project.results}[
        c
    ] == "not_designed"
    again.close()


def test_traces_of_deleted_elements_survive_undo_and_go_on_close(
    building: Project, tmp_path: Path
) -> None:
    path = saved(tmp_path, building)
    session = opened(path)
    session.apply_run(analysis_output(building, BS))
    c = column(building, 12000, 9000)
    footing = pad(building, c)
    project = session.current().project
    session.apply("Delete", ok(cmd.delete_elements(project, [c])))
    assert session.trace(c) is not None  # kept while the project is open
    session.undo()
    assert session.trace(c) is not None and session.trace(footing) is not None
    session.redo()  # deleted again; closing prunes its traces
    session.close()
    stored = read_traces(path)
    assert c not in stored and footing not in stored
    assert column(building, 0, 0) in stored


def test_a_run_writes_only_the_elements_asked_and_still_there(
    building: Project, tmp_path: Path
) -> None:
    session = opened(saved(tmp_path, building))
    output = analysis_output(building, BS)
    c, d = column(building, 0, 0), column(building, 6000, 0)
    assert set(session.apply_run(output, only={c})) == {c}
    assert {r.element_id for r in session.current().project.results} == {c}
    # an element deleted while the run was going gets nothing
    session.apply("Delete", ok(cmd.delete_elements(session.current().project, [d])))
    assert d not in session.apply_run(output)
    session.close()


def test_an_edit_during_the_run_leaves_that_element_out_of_date(
    building: Project, tmp_path: Path
) -> None:
    session = opened(saved(tmp_path, building))
    output = analysis_output(building, BS)  # snapshot before the edit
    c = column(building, 0, 0)
    session.apply("Edit", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    session.apply_run(output)
    status = {r.element_id: r.status for r in session.current().project.results}
    assert status[c] == "out_of_date"
    assert status[column(building, 6000, 4500)] == "not_designed"
    session.close()


def test_trace_route_returns_the_run_hash_and_marks_it_out_of_date(
    building: Project, tmp_path: Path
) -> None:
    path = saved(tmp_path, building)
    client = TestClient(create_app(TOKEN))
    assert (
        client.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).status_code
        == 200
    )
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    output = analysis_output(building, BS)
    session.apply_run(output)
    c = column(building, 0, 0)
    body = client.get(f"/api/v1/results/{c}/trace", headers=HEADERS).json()
    assert (body["input_hash"], body["current_hash"], body["out_of_date"]) == (
        output.hashes[c],
        output.hashes[c],
        False,
    )
    assert len(body["steps"]) == len(output.steps[c])
    assert body["steps"][0]["clause"]
    session.apply("Edit", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    body = client.get(f"/api/v1/results/{c}/trace", headers=HEADERS).json()
    assert body["input_hash"] == output.hashes[c]
    assert body["current_hash"] != output.hashes[c] and body["out_of_date"] is True
    assert client.get("/api/v1/results/NOPE/trace", headers=HEADERS).status_code == 404
    assert client.get(f"/api/v1/results/{c}/trace").status_code == 401
    client.post("/api/v1/project/close", headers=HEADERS)
    assert client.get(f"/api/v1/results/{c}/trace", headers=HEADERS).status_code == 409


def test_a_file_before_schema_3_opens_with_no_traces(building: Project, tmp_path: Path) -> None:
    path = saved(tmp_path, building)
    conn = sqlite3.connect(path, isolation_level=None)
    try:  # as a schema 2 file looks: no traces, element-keyed drawing edits (before 6.4b)
        conn.execute("DROP TABLE traces")
        conn.execute("DROP TABLE drawing_edits")
        conn.execute(
            "CREATE TABLE drawing_edits (element_id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
            " data TEXT NOT NULL)"
        )
        conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    finally:
        conn.close()
    session = opened(path)  # migrated to the latest schema on open
    assert session.trace(column(building, 0, 0)) is None
    session.apply_run(analysis_output(building, BS))
    session.close()
    assert read_traces(path)


@pytest.mark.timing
def test_autosave_with_15_storey_traces_is_under_1_s(
    building_15storey: Project, tmp_path: Path
) -> None:
    output = analysis_output(building_15storey, get_code("BS8110"))
    session = opened(saved(tmp_path, building_15storey))
    session.apply_run(output)
    size = sum(len(t.blob) for t in read_traces_in(session, output.results))
    times = []
    for _ in range(3):
        started = time.perf_counter()
        session.save()
        times.append(time.perf_counter() - started)
    print(f"traces {size / 1e6:.1f} MB compressed; saves {[round(t, 3) for t in times]} s")
    assert max(times) < 1.0
    session.close()


def read_traces_in(session: ProjectSession, results: Any) -> list[Any]:
    found = [session.trace(r.element_id) for r in results]
    assert all(found)
    return found


def test_a_damaged_trace_is_a_file_error() -> None:
    from engine.io.errors import ProjectFileError
    from engine.io.traces import StoredTrace

    with pytest.raises(ProjectFileError, match="damaged"):
        decode_trace(StoredTrace("h", b"not zlib"))
    with pytest.raises(ProjectFileError, match="not a list"):
        decode_trace(StoredTrace("h", zlib.compress(b'{"a": 1}')))
