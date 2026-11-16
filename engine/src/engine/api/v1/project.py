"""/api/v1/project: create, open, save, close, recovery, settings (spec 08 steps 1-3).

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
    SettingsResponse,
    UpdateSettingsRequest,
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
    return ProjectResponse(
        path=str(opened.path),
        project=opened.project,
        code_label=opened.project.settings.code_label(),
        notice=opened.notice,
    )


@router.post("/create")
def post_create(body: CreateProjectRequest, request: Request) -> ProjectResponse:
    """Create a new project file and open it.

    The path must not exist unless `overwrite`; replacing the open project or one open in
    another window is 409.
    """
    session = _session(request)
    path = Path(body.path)
    return _response(_run(lambda: session.create(path, body.settings, body.overwrite)))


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


@router.get("/current")
def get_current(request: Request) -> ProjectResponse | None:
    """The open project, or null (the UI asks after a reload)."""
    session = _session(request)
    with session.lock:
        if session.path is None:
            return None
        return _response(session.current())


@router.post("/settings")
def post_settings(body: UpdateSettingsRequest, request: Request) -> SettingsResponse:
    """Replace the project settings (autosaved). A design-affecting change (code, edition,
    materials of the chosen code, covers, bar mark) marks every designed result out of date.
    """
    session = _session(request)

    def update() -> SettingsResponse:
        with session.lock:
            marked = session.update_settings(body.settings)
            opened = _response(session.current())
        return SettingsResponse(**dict(opened), marked_out_of_date=marked)

    return _run(update)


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
