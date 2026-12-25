"""/api/v1/results/notes (spec 24 step 24a-2): the Structural Notes as a background job.

POST /results/notes starts the book (poll and cancel it with /jobs/{id}); GET
/results/notes/{job_id}.pdf hands the book over once (its bytes are freed after download, on
the next job, on project close or after 30 minutes). The download says which model revision
the book was built from and whether the model has changed since.
"""

import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from engine.io.session import NotesRequestError
from engine.jobs.runner import JobBusyError
from engine.reports.notes import MODULES, NotesHeader

from .jobs import JobOut, out
from .project import run_session_action, session_of

router = APIRouter()
PDF = "application/pdf"
_TEXT = Field(default="", max_length=200)
LATER_MODULES = {"structural_layout": "24c", "load_path": "24b", "bar_schedule": "24c"}
CHANGED = "model changed since this book was built"


class NotesHeaderIn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    project: str = _TEXT
    client: str = _TEXT
    engineer: str = _TEXT
    checker: str = _TEXT
    company: str = _TEXT
    report_number: str = _TEXT
    revision: str = _TEXT
    date: str = _TEXT
    status: str = _TEXT


class NotesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    coverage: Literal["typical", "all", "selected"] = "typical"
    element_ids: list[str] = []
    modules: list[str] | None = None  # None: every module built so far
    detail: Literal["standard", "full"] = "full"
    exclude_out_of_date: bool = False
    header: NotesHeaderIn = NotesHeaderIn()


@router.post("/results/notes")
def post_notes(request: Request, body: NotesRequest) -> JobOut:
    later = [m for m in body.modules or [] if m in LATER_MODULES]
    if later:
        steps = "/".join(sorted({LATER_MODULES[m] for m in later}))
        raise HTTPException(422, f"{', '.join(later)}: comes in {steps}")
    unknown = [m for m in body.modules or [] if m not in MODULES]
    if unknown:
        raise HTTPException(422, f"unknown module {', '.join(unknown)}")
    modules = [m for m in MODULES if body.modules is None or m in body.modules]
    session = session_of(request)

    def run() -> JobOut:
        project = session.current().project
        h = body.header
        header = NotesHeader(
            project=h.project or project.settings.name,
            client=h.client or project.settings.client,
            engineer=h.engineer or project.settings.engineer,
            checker=h.checker,
            company=h.company or project.title_block.company,
            report_number=h.report_number,
            revision=h.revision,
            date_text=h.date,
            status=h.status,
        )
        try:
            status = session.start_notes(
                body.coverage,
                body.element_ids,
                modules,
                body.detail,
                body.exclude_out_of_date,
                header,
            )
        except NotesRequestError as error:
            raise HTTPException(422, str(error)) from error
        except JobBusyError as error:
            raise HTTPException(409, str(error)) from error
        return out(status)

    return run_session_action(run)


@router.get(
    "/results/notes/{job_id}.pdf",
    response_class=Response,
    responses={200: {"content": {PDF: {"schema": {"type": "string", "format": "binary"}}}}},
)
def get_notes_pdf(request: Request, job_id: str) -> Response:
    """The built book, once. Headers: X-Model-Revision (the snapshot it was built from),
    X-Model-Changed (true when the model has changed since) and X-Notes-Warning then."""
    session = session_of(request)

    def run() -> Response:
        opened = session.current()
        jobs = session.analysis_jobs
        status = jobs.status(job_id)
        if status is None or status.kind != "notes":
            raise HTTPException(404, f"no book {job_id}")
        if status.state == "running":
            raise HTTPException(409, "the book is still being built")
        if status.state == "failed":
            raise HTTPException(422, status.error or "the book failed")
        book = jobs.take_book(job_id)
        if book is None:
            raise HTTPException(
                410, "the book is no longer held (downloaded, cancelled or expired)"
            )
        name = opened.project.settings.name or "project"
        file_name = re.sub(
            r"[^A-Za-z0-9._ -]", "-", f"{name} - structural notes - {date.today()}.pdf"
        )
        changed = book.revision != opened.history.model_revision
        headers = {
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "X-Model-Revision": str(book.revision),
            "X-Model-Changed": "true" if changed else "false",
        }
        if changed:
            headers["X-Notes-Warning"] = CHANGED
        return Response(book.pdf, media_type=PDF, headers=headers)

    return run_session_action(run)
