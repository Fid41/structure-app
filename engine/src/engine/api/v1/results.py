"""/api/v1/results/{element_id}/trace (spec 17 step 2b).

An analysed element's calc steps, as stored by the run that produced them, with that run's
input hash and the element's current one: when they differ the trace is out of date (the UI
marks it). 404 when the element has no stored trace; 409 when no project is open.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from engine.analysis.dependencies import input_hashes
from engine.calc_trace.schemas import CalcStepModel
from engine.io.traces import decode_trace

from .project import run_session_action, session_of

router = APIRouter()


class TraceResponse(BaseModel):
    element_id: str
    input_hash: str  # of the run that produced the steps
    current_hash: str | None  # the element's inputs now (None: element deleted)
    out_of_date: bool
    steps: list[CalcStepModel]  # as the calc panel renders them


@router.get("/results/{element_id}/trace")
def get_trace(request: Request, element_id: str) -> TraceResponse:
    session = session_of(request)

    def run() -> TraceResponse:
        with session.lock:
            stored = session.trace(element_id)
            if stored is None:
                raise HTTPException(404, f"{element_id} has no stored calc trace")
            current = input_hashes(session.current().project).get(element_id)
        return TraceResponse(
            element_id=element_id,
            input_hash=stored.input_hash,
            current_hash=current,
            out_of_date=current != stored.input_hash,
            steps=[CalcStepModel.model_validate(d) for d in decode_trace(stored)],
        )

    return run_session_action(run)
