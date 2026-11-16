"""/api/v1/project: create, open, save and close the project file (spec 08 step 1).

The engine holds one open project for the session (`ProjectSession` on `app.state`).
Creating or opening while a project is open is refused (409): the UI closes it first,
so nothing is dropped silently. File problems are 422 with the store's message.
"""

import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from engine.io.errors import ProjectFileError
from engine.io.project_store import create_project, open_project, save_project
from engine.model.project import Project

from .project_schemas import (
    CloseProjectResponse,
    CreateProjectRequest,
    OpenProjectRequest,
    ProjectResponse,
)

router = APIRouter(prefix="/project")

NO_PROJECT = "no project is open"
ALREADY_OPEN = "a project is already open ({name}); close it first"


class ProjectSession:
    """The open project and its file. Requests run on worker threads, hence the lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.path: Path | None = None
        self.project: Project | None = None

    def response(self) -> ProjectResponse:
        if self.path is None or self.project is None:
            raise HTTPException(status_code=409, detail=NO_PROJECT)
        return ProjectResponse(path=str(self.path), project=self.project)

    def require_closed(self) -> None:
        if self.path is not None:
            raise HTTPException(status_code=409, detail=ALREADY_OPEN.format(name=self.path.name))

    def set(self, path: Path, project: Project) -> ProjectResponse:
        self.path, self.project = path, project
        return self.response()


def _session(request: Request) -> ProjectSession:
    session: ProjectSession = request.app.state.project_session
    return session


@router.post("/create")
def post_create(body: CreateProjectRequest, request: Request) -> ProjectResponse:
    """Create a new project file (the path must not exist) and open it."""
    session = _session(request)
    with session.lock:
        session.require_closed()
        path = Path(body.path)
        try:
            project = create_project(path, body.settings)
        except ProjectFileError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.set(path, project)


@router.post("/open")
def post_open(body: OpenProjectRequest, request: Request) -> ProjectResponse:
    """Open an existing project file (an older file is migrated first)."""
    session = _session(request)
    with session.lock:
        session.require_closed()
        path = Path(body.path)
        try:
            project = open_project(path)
        except ProjectFileError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.set(path, project)


@router.post("/save")
def post_save(request: Request) -> ProjectResponse:
    """Write the open project to its file; returns it with the new `modified` time."""
    session = _session(request)
    with session.lock:
        current = session.response()
        try:
            saved = save_project(Path(current.path), current.project)
        except ProjectFileError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return session.set(Path(current.path), saved)


@router.post("/close")
def post_close(request: Request) -> CloseProjectResponse:
    """Forget the open project. Does not save: the UI saves first (autosave in step 2)."""
    session = _session(request)
    with session.lock:
        was_open = session.path is not None
        session.path, session.project = None, None
        return CloseProjectResponse(closed=was_open)
