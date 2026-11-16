"""/api/v1/project: create, open, save, close, recovery (spec 08 steps 1-2).

The engine holds one open project for the session (`ProjectSession` on `app.state`).
Session conflicts (none open, one already open, open in another window) are 409; file
problems are 422 with the store's message.
"""

from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request

from engine.io.errors import ProjectFileError
from engine.io.lock import ProjectInUseError
from engine.io.session import Opened, ProjectSession, SessionStateError

from .project_schemas import (
    BackupOut,
    CloseProjectResponse,
    CreateProjectRequest,
    OpenProjectRequest,
    ProjectResponse,
    RecoverProjectRequest,
    RecoveryResponse,
    SaveStatusResponse,
    absolute_path,
)

router = APIRouter(prefix="/project")


def _session(request: Request) -> ProjectSession:
    session: ProjectSession = request.app.state.project_session
    return session


def _run[R](action: Callable[[], R]) -> R:
    """Map session and file errors to HTTP status codes."""
    try:
        return action()
    except (SessionStateError, ProjectInUseError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ProjectFileError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _response(opened: Opened) -> ProjectResponse:
    return ProjectResponse(path=str(opened.path), project=opened.project, notice=opened.notice)


@router.post("/create")
def post_create(body: CreateProjectRequest, request: Request) -> ProjectResponse:
    """Create a new project file (the path must not exist) and open it."""
    session = _session(request)
    return _response(_run(lambda: session.create(Path(body.path), body.settings)))


@router.post("/open")
def post_open(body: OpenProjectRequest, request: Request) -> ProjectResponse:
    """Open a project file. `notice` explains a crash recovery or a backup fallback."""
    session = _session(request)
    return _response(_run(lambda: session.open(Path(body.path))))


@router.post("/save")
def post_save(request: Request) -> ProjectResponse:
    """Write the open project to its file; returns it with the new `modified` time."""
    session = _session(request)

    def save() -> Opened:
        with session.lock:
            session.save()
            return session.current()

    return _response(_run(save))


@router.post("/close")
def post_close(request: Request) -> CloseProjectResponse:
    """Save pending changes, snapshot if saved since the last one, release the lock.

    422 (project still open) if the pending changes cannot be saved.
    """
    return CloseProjectResponse(closed=_run(_session(request).close))


@router.get("/status")
def get_status(request: Request) -> SaveStatusResponse:
    """Autosave state of the open project; polled by the status bar."""
    status = _session(request).status()
    return SaveStatusResponse(state=status.state, saved_at=status.saved_at, message=status.message)


@router.get("/recovery")
def get_recovery(path: str = Query(min_length=1, max_length=4096)) -> RecoveryResponse:
    """Lock state and snapshots of a project file, for the start screen's Recover offer."""
    file = Path(_run(lambda: absolute_path(path)))
    info = _run(lambda: ProjectSession.recovery_info(file))
    backups = [BackupOut(name=b.path.name, saved_at=b.saved_at) for b in info.backups]
    return RecoveryResponse(lock=info.lock, backups=backups)


@router.post("/recover")
def post_recover(body: RecoverProjectRequest, request: Request) -> ProjectResponse:
    """Replace the project file with a snapshot (newest valid one by default) and open it."""
    session = _session(request)
    return _response(_run(lambda: session.recover(Path(body.path), body.backup)))
