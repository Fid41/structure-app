"""Structural Notes as a job (spec 24 step 24a-2): coverage (typical, all, selected), the guard
on out-of-date and undesigned elements, the job in a child process, the book held until it is
downloaded, the next job, project close or 30 minutes, cancel, and the routes. On the designed
4-storey building on pads with grid G1 (BS 8110). Child processes: run in the serial pass."""

import shutil
import time
from collections.abc import Iterator
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, opened, saved
from detailing.test_column_runs import founded
from drawings.fixtures import GRID
from engine.api import create_app
from engine.io.session import NotesRequestError, ProjectSession
from engine.jobs import runner
from engine.jobs.notes_child import groups
from engine.jobs.runner import AnalysisJobs, JobStatus
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.reports.notes import NotesHeader, build_notes
from engine.reports.notes.coverage import coverage_entries
from engine.reports.notes.explain import MODULE_TEXT
from jobs.analysis_children import held_notes_child

pytestmark = pytest.mark.timing

WAIT_s = 120.0
HEADER = NotesHeader(project="Building 4 storey", report_number="SN-01")


@pytest.fixture(scope="module")
def designed_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The building designed by a real Design job, saved with its traces."""
    folder = tmp_path_factory.mktemp("designed")
    session = opened(saved(folder, founded().model_copy(update={"grids": (GRID,)})))
    status = finished(session.analysis_jobs, session.start_analysis("design"))
    assert status.state == "done", status
    session.save()
    session.close()
    return folder / "job.mtsd"


@pytest.fixture
def session(designed_file: Path, tmp_path: Path) -> Iterator[ProjectSession]:
    path = tmp_path / "job.mtsd"
    shutil.copy(designed_file, path)
    s = opened(path)
    yield s
    s.close()


def finished(jobs: AnalysisJobs, job: JobStatus) -> JobStatus:
    status = jobs.join(job.id, WAIT_s)
    assert status is not None and status.state != "running", status
    return status


def notes(s: ProjectSession, ids: list[str], exclude: bool = False) -> JobStatus:
    return s.start_notes(
        "selected", ids, ["basis", "beams", "columns", "summary"], "full", exclude, HEADER
    )


def text(pdf: bytes) -> str:
    return " ".join(" ".join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf)).pages)


def test_typical_coverage_prints_one_element_per_group(session: ProjectSession) -> None:
    project = session.current().project
    entries = coverage_entries(project, "typical", [], {}, groups(project))
    printed = {e.element_id for e in entries if e.printed}
    assert {"B1", "B2", "B3", "B4", "C1", "C2", "C4", "C5", "F1", "F2", "F4", "F5"} <= printed
    assert {"S1", "S2", "S3", "S4"} <= printed and not {"S5", "S6", "S7", "S8"} & printed
    typical = {e.element_id: e.typical_of for e in entries if e.typical_of}
    assert typical["B5"] == "B1" and typical["B6"] == "B2" and typical["B13"] == "B1"
    assert typical["C3"] == "C1" and typical["C8"] == "C2" and typical["F9"] == "F1"
    assert typical["S5"] == "S1"  # same plan position on the floor above (slab plan L1–L2)
    for e in entries:  # each typical element points at a printed one
        assert e.typical_of is None or e.typical_of in printed
    every = coverage_entries(project, "all", [], {}, groups(project))
    assert all(e.printed for e in every) and len(every) == len(entries)
    # the group's first line excluded: the next line is printed, the rest typical of it
    shifted = coverage_entries(project, "typical", [], {"B1": "out of date"}, groups(project))
    by_id = {e.element_id: e for e in shifted}
    assert by_id["B1"].excluded == "out of date" and by_id["B5"].printed
    assert by_id["B13"].typical_of == "B5"


def test_job_book_equals_a_direct_build_with_its_model_revision(session: ProjectSession) -> None:
    jobs = session.analysis_jobs
    job = notes(session, ["B1", "C5"])
    seen = set()
    while (status := jobs.status(job.id)) is not None and status.state == "running":
        seen.add(status.message)
        time.sleep(0.05)
    assert status is not None and (status.kind, status.state) == ("notes", "done"), status
    assert any(m.startswith("Laying out pages: ") for m in seen) or status.done == status.total
    opened_now = session.current()
    revision = opened_now.history.model_revision
    book = jobs.take_book(job.id)
    assert book is not None and book.revision == revision
    project = opened_now.project
    entries = coverage_entries(project, "selected", ["B1", "C5"], {})
    direct = build_notes(
        project,
        replace(HEADER, model_revision=revision),
        ["basis", "beams", "columns", "summary"],
        entries,
        {k: session.trace(k) for k in ("B1", "C5")},  # type: ignore[misc]
        "full",
    )
    assert book.pdf == direct
    assert f"SN-01 · Model revision {revision}" in text(book.pdf)


def test_guard_refuses_stale_and_undesigned_elements_unless_excluded(
    session: ProjectSession,
) -> None:
    storey = session.current().project.storeys[0].id
    applied = cmd.add_column(session.current().project, PlanPoint(-3000.0, 0.0), storey)
    session.apply("Add column", applied.project)
    added = applied.created[0]
    session.apply(
        "Deepen B1", cmd.set_property(session.current().project, ["B1"], "h_mm", 500).project
    )
    # B1's depth reaches C5 too (through S1 and the B3+B4 line): use a column still current
    status_of = {r.element_id: r.status for r in session.current().project.results}
    current = next(c for c in (f"C{i}" for i in range(1, 10)) if status_of[c] != "out_of_date")
    with pytest.raises(NotesRequestError, match=rf"B1 \(out of date\).*{added} \(not designed\)"):
        notes(session, ["B1", added, current])
    with pytest.raises(NotesRequestError, match="no element X9"):
        notes(session, ["X9"])
    status = finished(session.analysis_jobs, notes(session, ["B1", added, current], exclude=True))
    book = session.analysis_jobs.take_book(status.id)
    assert book is not None
    words = text(book.pdf)
    assert "excluded – out of date" in words and "excluded – not designed" in words
    assert "B1 – Beam, L1" not in words  # excluded: no section
    assert f"{current} – Column, L1 to L4" in words


def test_the_book_is_freed_after_download_next_job_close_and_30_minutes(
    session: ProjectSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = session.analysis_jobs
    first = finished(jobs, notes(session, ["C5"]))
    assert jobs.take_book(first.id) is not None
    assert jobs.take_book(first.id) is None  # once only
    second = finished(jobs, notes(session, ["C5"]))
    assert jobs.has_book(second.id)
    third = finished(jobs, notes(session, ["C5"]))
    assert not jobs.has_book(second.id) and jobs.has_book(third.id)  # the next job frees it
    jobs.cancel_all()  # what project close does
    assert not jobs.has_book(third.id)
    monkeypatch.setattr(runner, "PDF_KEEP_s", 0.2)
    fourth = finished(jobs, notes(session, ["C5"]))
    deadline = time.monotonic() + 10
    while jobs.has_book(fourth.id) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not jobs.has_book(fourth.id)  # expired


def test_cancel_leaves_no_book_and_no_running_job(session: ProjectSession) -> None:
    jobs = AnalysisJobs(session._store_job, notes_target=held_notes_child)
    session.analysis_jobs = jobs
    job = notes(session, ["C5"])
    process = jobs._jobs[job.id].process
    cancelled = jobs.cancel(job.id)
    assert cancelled is not None and cancelled.state == "cancelled"
    assert not process.is_alive() and not jobs.has_book(job.id)
    assert jobs.take_book(job.id) is None
    again = notes(session, ["C5"])  # nothing stuck: a new job starts
    assert jobs.cancel(again.id) is not None


def test_save_while_a_book_is_built_stays_under_1_s(session: ProjectSession) -> None:
    session.analysis_jobs = AnalysisJobs(session._store_job, notes_target=held_notes_child)
    job = notes(session, ["C5"])
    start = time.perf_counter()
    session.save()
    assert time.perf_counter() - start < 1.0
    session.analysis_jobs.cancel(job.id)


def test_routes(designed_file: Path, tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    shutil.copy(designed_file, path)
    c = TestClient(create_app(TOKEN))
    assert c.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).is_success

    def post(body: dict[str, object]) -> Response:
        return c.post("/api/v1/results/notes", json=body, headers=HEADERS)

    unknown = post({"modules": ["basis", "wind_report"]})  # every spec 24 module is built
    assert unknown.status_code == 422 and "unknown module wind_report" in unknown.text
    assert post({"coverage": "selected", "element_ids": ["X9"]}).status_code == 422
    job = post(
        {
            "coverage": "selected",
            "element_ids": ["C5"],
            "explanations": True,
            "header": {"report_number": "SN-01"},
        }
    )
    assert job.status_code == 200 and job.json()["kind"] == "notes"
    job_id = job.json()["id"]
    url = f"/api/v1/results/notes/{job_id}.pdf"
    session = c.app.state.project_session  # type: ignore[attr-defined]
    finished(session.analysis_jobs, session.analysis_jobs.status(job_id))
    pdf = c.get(url, headers=HEADERS)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert MODULE_TEXT["columns"] in text(pdf.content)
    revision = session.current().history.model_revision
    assert pdf.headers["X-Model-Revision"] == str(revision)
    assert pdf.headers["X-Model-Changed"] == "false" and "X-Notes-Warning" not in pdf.headers
    assert "structural notes" in pdf.headers["Content-Disposition"]
    assert c.get(url, headers=HEADERS).status_code == 410  # handed over once
    again = post({"coverage": "selected", "element_ids": ["C5"]}).json()["id"]
    finished(session.analysis_jobs, session.analysis_jobs.status(again))
    storey = session.current().project.storeys[0].id
    edited = cmd.add_column(session.current().project, PlanPoint(-3000.0, 0.0), storey).project
    session.apply("Add column", edited)  # the model changes after the book was built
    changed = c.get(f"/api/v1/results/notes/{again}.pdf", headers=HEADERS)
    assert changed.headers["X-Model-Changed"] == "true"
    assert MODULE_TEXT["columns"] not in text(changed.content)  # off unless asked for
    assert changed.headers["X-Notes-Warning"] == "model changed since this book was built"
    assert c.get("/api/v1/results/notes/J99.pdf", headers=HEADERS).status_code == 404
    assert c.get(url).status_code == 401
    c.post("/api/v1/project/close", headers=HEADERS)
