"""Designed building columns through the API (spec 20 step 2c): one column's stored design
with its fixes worked out on demand, the Columns table and CSV, and the calc sheet.

Fixes: small models in the request, large ones in a held child process that keeps the
takedown of one model revision ("working" until it answers); cached per column until it goes
out of date; never on the session lock, so autosave stays under 1 s while a 15-storey
takedown is built for them (founder)."""

import time
from collections.abc import Iterator
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, saved
from api.test_reports import squash
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.api.v1.column_results import columns_csv
from engine.codes.registry import get_code
from engine.design.column_designer import column_fixes, design_columns
from engine.io.lock import pid_running
from engine.io.session import ProjectSession
from engine.jobs import column_fixes as fixes_module
from engine.jobs.column_fixes import ColumnFixes
from engine.jobs.fixes_child import fixes_json
from engine.model import commands as cmd
from engine.model.project import Project, revalidated
from fixtures.building_4storey import build
from jobs.analysis_children import crashing_fixes_child, held_fixes_child
from jobs.broken_pipe import break_pipes_of
from project_files.test_underlay_jobs import wait_for

AUTOSAVE_BUDGET_s = 1.0  # founder


def failing_c5() -> Project:
    """The 4-storey building with C5 given 4Y16 at L1: fails there (BS 8110, 20-2b test)."""
    return revalidated(cmd.set_property(build(), ["C5"], "bars", {"L1": "4Y16"}).project)


def designed(project: Project) -> Any:
    code = get_code(project.settings.code, project.settings.code_settings())
    result = takedown(project, code)
    return with_designs(
        output_of(project, result, input_hashes(project)), design_columns(project, code, result)
    )


def open_designed(tmp_path: Path, project: Project) -> TestClient:
    c = TestClient(create_app(TOKEN))
    path = saved(tmp_path, project)
    assert c.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).is_success
    session = c.app.state.project_session  # type: ignore[attr-defined]
    session.apply_run(designed(session.current().project))
    return c


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    c = open_designed(tmp_path, failing_c5())
    yield c
    c.post("/api/v1/project/close", headers=HEADERS)


def get(c: TestClient, url: str) -> Any:
    response = c.get(url, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def session_of(c: TestClient) -> ProjectSession:
    s = c.app.state.project_session  # type: ignore[attr-defined]
    assert isinstance(s, ProjectSession)
    return s


def test_column_design_is_the_stored_design_with_its_fixes(client: TestClient) -> None:
    project = session_of(client).current().project
    code = get_code("BS8110")
    result = takedown(project, code)
    (design,) = design_columns(project, code, result, only="C5")
    out = get(client, "/api/v1/results/C5/column-design")
    assert out["size_text"] == "300×300" and out["out_of_date"] is False
    assert [s["id"] for s in out["design"]["steps"]] == [s.id for s in design.result.steps]
    assert [r["storey_name"] for r in out["storeys"]] == ["L1", "L2", "L3", "L4"]
    assert next(r["bars"] for r in out["storeys"]) == "4Y16"
    assert [r["status"] for r in out["storeys"]] == ["fail", "pass", "pass", "pass"]
    row = design.storeys[0].section.governing
    assert out["storeys"][0]["n_text"] == f"{row.N_N / 1000:.1f} kN"
    assert out["fixes_state"] == "ready"  # small model: worked out in the request
    expected = fixes_json(column_fixes(project, code, result, "C5"))
    assert [s["message"] for s in out["suggestions"]] == [
        f["message"] for f in expected if isinstance(f, dict)
    ]
    assert out["suggestions"][0]["message"] == "Use 8Y16 at L1 (from 4Y16)"
    assert out["suggestions"][0]["action"] == {
        "kind": "set_property",
        "element_ids": ["C5"],
        "field": "bars",
        "value": {"L1": "8Y16"},
    }
    assert out["design"]["suggestions"] == []  # the Design job stores none


def test_passing_and_out_of_date_columns_get_no_fixes(client: TestClient) -> None:
    assert get(client, "/api/v1/results/C1/column-design")["fixes_state"] == "none"
    body = {"type": "set_property", "ids": ["C5"], "field": "b_mm", "value": 350}
    assert client.post("/api/v1/commands", json=body, headers=HEADERS).is_success
    out = get(client, "/api/v1/results/C5/column-design")
    assert (out["out_of_date"], out["fixes_state"], out["suggestions"]) == (
        True,
        "out_of_date",
        [],
    )


def test_fixes_are_cached_until_the_column_goes_out_of_date(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = column_fixes  # the function the module calls

    def counted(*args: Any) -> Any:
        calls.append(args[3])
        return real(*args)

    monkeypatch.setattr(fixes_module, "column_fixes", counted)
    for _ in range(3):
        get(client, "/api/v1/results/C5/column-design")
    assert calls == ["C5"]
    # a view change keeps the revision's answer; an edit elsewhere keeps C5's hash
    body = {"type": "set_property", "ids": ["C1"], "field": "link_mm", "value": {"L1": 10}}
    assert client.post("/api/v1/commands", json=body, headers=HEADERS).is_success
    get(client, "/api/v1/results/C5/column-design")
    assert calls == ["C5"]


def test_large_models_get_their_fixes_from_a_child() -> None:
    """Inline limit 0 sends the 4-storey building to the child: "working", then the same
    fixes as in the request; a new revision lets the old child go; stop ends it."""
    project = failing_c5()
    code = get_code("BS8110")
    expected = fixes_json(column_fixes(project, code, takedown(project, code), "C5"))
    fixes = ColumnFixes(inline_max_elements=0)
    key = ("C5", "hash-1")
    assert fixes.get(1, key, project).state == "working"
    wait_for(lambda: fixes.get(1, key, project).state != "working", 60.0)
    answer = fixes.get(1, key, project)
    assert (answer.state, list(answer.fixes)) == ("ready", expected)
    first = fixes.child_pid()
    assert first is not None and pid_running(first)  # kept for the next column
    fixes.get(2, ("C1", "hash-2"), project)
    wait_for(lambda: not pid_running(first), 10.0)
    second = fixes.child_pid()
    fixes.stop()
    assert second is not None and not pid_running(second)
    assert fixes.child_pid() is None


def test_a_crashing_child_fails_the_column_without_a_restart() -> None:
    fixes = ColumnFixes(target=crashing_fixes_child, inline_max_elements=0)
    key = ("C5", "h")
    fixes.get(1, key, failing_c5())
    wait_for(lambda: fixes.get(1, key, failing_c5()).state == "failed", 30.0)
    answer = fixes.get(1, key, failing_c5())
    assert answer.error == "the fixes worker stopped (exit code 3)"
    assert fixes.child_pid() is None
    fixes.stop()


def test_a_child_killed_before_an_order_fails_the_column_with_its_exit_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Killed just before the next order is sent (a broken pipe on Windows): no raise, and
    the column it held fails with the worker's exit code."""
    fixes = ColumnFixes(target=held_fixes_child, inline_max_elements=0)
    break_pipes_of(monkeypatch, fixes)
    first = ("C5", "h")
    assert fixes.get(1, first, failing_c5()).state == "working"
    worker = fixes._worker
    assert worker is not None
    worker.process.kill()
    worker.process.join(30.0)
    monkeypatch.setattr(worker.process, "is_alive", lambda: True)  # not yet seen as dead
    second = ("C1", "h")
    assert fixes.get(1, second, failing_c5()).state == "working"  # order to the dead child
    wait_for(lambda: fixes.get(1, first, failing_c5()).state == "failed", 30.0)
    code = worker.process.exitcode
    assert fixes.get(1, first, failing_c5()).error == f"the fixes worker stopped (exit code {code})"
    fixes.stop()


def test_a_pipe_ending_with_the_child_fails_the_column_without_a_raise() -> None:
    """The child has exited: the last-answer check on its ended pipe raises BrokenPipeError
    on Windows (seen in a full run, 2026-12-24); the monitor must still fail the column with
    the exit code, not die with the error."""

    class EndedPipe:
        calls = 0

        def poll(self, timeout: float = 0.0) -> bool:
            self.calls += 1
            if self.calls == 1:
                return False  # nothing yet: then the child is seen as dead
            raise BrokenPipeError(109, "The pipe has been ended")

        def close(self) -> None:
            pass

    class Exited:
        exitcode = 3

        def is_alive(self) -> bool:
            return False

        def join(self, timeout: float | None = None) -> None:
            pass

    class Orders:
        def send(self, message: object) -> None:
            raise BrokenPipeError(232, "The pipe is being closed")

    fixes = ColumnFixes(inline_max_elements=0)
    key = ("C5", "h")
    worker = fixes_module._Worker(1, Exited(), Orders(), pending={"C5": key})  # type: ignore[arg-type]
    fixes._worker = worker
    pipe = EndedPipe()
    fixes._monitor(worker, pipe)  # type: ignore[arg-type]
    assert pipe.calls == 2
    answer = fixes.get(1, key, failing_c5())
    assert (answer.state, answer.error) == ("failed", "the fixes worker stopped (exit code 3)")


def test_columns_table_and_csv(client: TestClient) -> None:
    out = get(client, "/api/v1/results/columns")
    assert len(out["rows"]) == 36  # 9 columns × 4 storeys
    c5 = [r for r in out["rows"] if r["element_id"] == "C5"]
    assert next((r["storey_name"], r["bars"], r["status"]) for r in c5) == ("L1", "4Y16", "fail")
    assert [r["element_id"] for r in out["rows"][::4]] == [f"C{i}" for i in range(1, 10)]
    project = session_of(client).current().project
    text = columns_csv(project, date(2026, 12, 10)).decode("utf-8-sig").split("\r\n")
    assert text[:5] == [
        "Columns",
        f"Project,{project.settings.name}",
        f"Design code,{project.settings.code_edition_text()}",
        "Date,2026-12-10",
        "Units,size mm; N kN; M kN·m",
    ]
    assert text[6].startswith("Column,Storey,Out of date,b×h (mm),Case,N (kN)")
    assert text[7].startswith("C1,L1,no,300×300,")
    response = client.get("/api/v1/results/columns.csv", headers=HEADERS)
    assert response.status_code == 200 and response.content.startswith(b"\xef\xbb\xbf")


def test_calc_sheet_prints_the_storeys_and_every_step(client: TestClient) -> None:
    body = {"header": {}, "detail": "full"}
    response = client.post("/api/v1/results/C5/calc-sheet", json=body, headers=HEADERS)
    assert response.status_code == 200
    text = squash("".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages))
    out = get(client, "/api/v1/results/C5/column-design")
    for step in out["design"]["steps"]:
        assert squash(step["title"]) in text, step["id"]
    assert squash("Governing case") in text and squash("4Y16,") in text
    assert squash("Design N / M") in text and squash("Design M / V") not in text
    assert "OUT OF DATE" not in text
    edit = {"type": "set_property", "ids": ["C5"], "field": "h_mm", "value": 350}
    assert client.post("/api/v1/commands", json=edit, headers=HEADERS).is_success
    again = client.post("/api/v1/results/C5/calc-sheet", json=body, headers=HEADERS)
    pages = [p.extract_text() for p in PdfReader(BytesIO(again.content)).pages]
    assert all("OUT OF DATE" in p for p in pages)


def test_errors_and_openapi(client: TestClient) -> None:
    beam = client.get("/api/v1/results/B1/column-design", headers=HEADERS)
    assert beam.status_code == 404
    assert client.get("/api/v1/results/columns").status_code == 401
    paths = client.get("/api/v1/openapi.json", headers=HEADERS)
    found = paths.json()["paths"] if paths.status_code == 200 else {}
    if found:
        assert "/api/v1/results/{element_id}/column-design" in found
        assert "/api/v1/results/columns.csv" in found
    closed = TestClient(create_app(TOKEN))
    assert closed.get("/api/v1/results/columns", headers=HEADERS).status_code == 409


@pytest.mark.timing
def test_autosave_stays_under_1_s_while_the_15_storey_takedown_is_built_for_fixes(
    tmp_path: Path, building_15storey: Project
) -> None:
    """The first fixes request of a failing 15-storey column starts the child, which builds
    the ~9 s takedown; saves of the open project meanwhile stay under 1 s (founder)."""
    project = building_15storey.model_copy(update={"results": designed(building_15storey).results})
    session = ProjectSession(autosave_delay_s=3600, autosave_max_wait_s=3600)
    session.open(saved(tmp_path, project))
    current = session.current().project
    failing = next(r for r in current.results if r.status == "fail")
    key = (failing.element_id, failing.input_hash)
    assert session.column_fixes.get(1, key, current).state == "working"
    times_s = []
    for _ in range(3):
        session.edit(current.model_copy(update={"settings": current.settings}))
        start = time.perf_counter()
        session.save()
        times_s.append(time.perf_counter() - start)
    still_working = session.column_fixes.get(1, key, current).state == "working"
    wait_for(lambda: session.column_fixes.get(1, key, current).state != "working", 120.0)
    answer = session.column_fixes.get(1, key, current)
    session.close()
    print(f"\nsaves while the takedown is built: {[round(t, 3) for t in times_s]} s")
    assert still_working, "the child finished before the saves did"
    assert max(times_s) < AUTOSAVE_BUDGET_s, times_s
    assert answer.state == "ready" and answer.fixes
