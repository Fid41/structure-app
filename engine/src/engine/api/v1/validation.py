"""POST /api/v1/validate (spec 12 step 1): the open project's validation issues. Reads the
project only; nothing changes and nothing is recorded."""

from fastapi import APIRouter, Request

from engine.validation.rules import validate

from .project import run_session_action, session_of
from .validation_schemas import ValidationReportOut

router = APIRouter(tags=["validation"])


@router.post("/validate")
def post_validate(request: Request) -> ValidationReportOut:
    session = session_of(request)

    def check() -> ValidationReportOut:
        with session.lock:
            project = session.current().project
        return ValidationReportOut.from_domain(validate(project))

    return run_session_action(check)
