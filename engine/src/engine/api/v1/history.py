"""/api/v1/undo and /api/v1/redo (spec 10 step 1a).

The undo history lives in the engine session, so the model stays consistent: undo puts back
the whole model as it was before the last model edit (grids, storeys, settings, elements),
keeping the view settings and results. Nothing to undo or redo, or no project open, is 409.
"""

from collections.abc import Callable

from fastapi import APIRouter, Request

from engine.io.session import ProjectSession

from .grids_storeys import model_view
from .grids_storeys_schemas import ModelResponse
from .project import project_response, run_session_action, session_of

router = APIRouter()


def _step(request: Request, action: Callable[[ProjectSession], str]) -> ModelResponse:
    session = session_of(request)

    def run() -> ModelResponse:
        with session.lock:
            action(session)
            response = project_response(session.current())
        return ModelResponse(**dict(response), view=model_view(response.project))

    return run_session_action(run)


@router.post("/undo")
def post_undo(request: Request) -> ModelResponse:
    """Undo the last model edit; `history` names the next undo and the redo."""
    return _step(request, ProjectSession.undo)


@router.post("/redo")
def post_redo(request: Request) -> ModelResponse:
    """Redo the last undone edit."""
    return _step(request, ProjectSession.redo)
