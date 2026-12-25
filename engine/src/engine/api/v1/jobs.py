"""/api/v1/jobs (spec 17 step 2b-2): analyse the building as a background job.

POST /jobs/analyse, POST /jobs/design (spec 18) and POST /jobs/rerun-stale start a job (one
at a time: 409 while one runs); 422 when the model check finds errors; a re-run with nothing
out of date is 409.
GET /jobs/{id} polls it; POST /jobs/{id}/cancel kills it (nothing is stored). 404 for an
unknown job, 409 without an open project.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from engine.io.session import AnalysisBlockedError
from engine.jobs.runner import JobBusyError, JobKind, JobStatus

from .project import run_session_action, session_of

router = APIRouter()


class JobOut(BaseModel):
    id: str
    kind: Literal["analyse", "design", "rerun_stale", "notes"]
    state: Literal["running", "done", "failed", "cancelled"]
    done: int
    total: int
    message: str
    error: str | None
    written: int


def out(status: JobStatus) -> JobOut:
    return JobOut(**status.__dict__)


def _start(request: Request, kind: JobKind) -> JobOut:
    session = session_of(request)

    def run() -> JobOut:
        try:
            return out(session.start_analysis(kind))
        except AnalysisBlockedError as error:
            raise HTTPException(422, str(error)) from error
        except JobBusyError as error:
            raise HTTPException(409, str(error)) from error

    return run_session_action(run)


def _job(request: Request, job_id: str, cancel: bool) -> JobOut:
    session = session_of(request)

    def run() -> JobOut:
        session.current()  # 409 without an open project
        jobs = session.analysis_jobs
        status = jobs.cancel(job_id) if cancel else jobs.status(job_id)
        if status is None:
            raise HTTPException(404, f"no job {job_id}")
        return out(status)

    return run_session_action(run)


@router.post("/jobs/analyse")
def post_analyse(request: Request) -> JobOut:
    """Analyse the whole building (takedown) and store every element's result and trace."""
    return _start(request, "analyse")


@router.post("/jobs/design")
def post_design(request: Request) -> JobOut:
    """Analyse the building and design its beams from the same takedown (spec 18)."""
    return _start(request, "design")


@router.post("/jobs/rerun-stale")
def post_rerun_stale(request: Request) -> JobOut:
    """Analyse again and store only the out-of-date elements (and those without a result)."""
    return _start(request, "rerun_stale")


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: str) -> JobOut:
    return _job(request, job_id, cancel=False)


@router.post("/jobs/{job_id}/cancel")
def post_cancel(request: Request, job_id: str) -> JobOut:
    """Kill a running job; nothing it computed is stored."""
    return _job(request, job_id, cancel=True)
