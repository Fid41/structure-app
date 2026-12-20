"""Member drawing endpoints (spec 26 step 2, unit 6.4a): the list of drawings and one drawing's
scene, from the stored designs. The catalog is built in the request (the marks and bar runs
once, about 1 s for 4 storeys) and kept for the project's model revision and stored results;
a drawing is laid out when first opened."""

from fastapi import APIRouter, HTTPException, Request

from engine.design.errors import DesignInputError
from engine.drawings.catalog import DrawingCatalog, UnknownDrawingError
from engine.model.project import Project

from .drawings_schemas import DrawingHeadOut, DrawingListOut, DrawingOut
from .project import run_session_action, session_of

router = APIRouter()


def _catalog(request: Request) -> tuple[DrawingCatalog, str]:
    session = session_of(request)

    def run() -> tuple[str, int, Project]:
        with session.lock:
            opened = session.current()
            return str(opened.path), opened.history.model_revision, opened.project

    path, revision, project = run_session_action(run)
    try:  # built outside the session lock: autosave and edits go on meanwhile
        catalog = session.drawings.catalog(path, revision, project)
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    return catalog, project.settings.code_label()


@router.get("/results/drawings")
def get_drawings(request: Request) -> DrawingListOut:
    catalog, code_label = _catalog(request)
    return DrawingListOut(
        code_label=code_label, drawings=[DrawingHeadOut.of(h) for h in catalog.heads]
    )


@router.get("/results/drawings/{drawing_id}")
def get_drawing(request: Request, drawing_id: str) -> DrawingOut:
    catalog, _ = _catalog(request)
    try:
        drawing = catalog.drawing(drawing_id)
    except UnknownDrawingError as error:
        raise HTTPException(404, f"no drawing {drawing_id}") from error
    except DesignInputError as error:
        raise HTTPException(422, str(error)) from error
    return DrawingOut.of_drawing(drawing)
