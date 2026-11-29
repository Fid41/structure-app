"""/api/v1/project: create, open, save, close, recovery, settings (spec 08 steps 1-3).

The engine holds one open project for the session (`ProjectSession` on `app.state`).
Session conflicts (none open, one already open, open in another window) are 409; file
problems are 422 with the store's message.
"""

from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request

from engine.io.errors import ProjectFileError
from engine.io.history import HistoryError
from engine.io.lock import ProjectInUseError
from engine.io.session import Opened, ProjectSession, SessionStateError

from .project_schemas import (
    BackupOut,
    CloseProjectResponse,
    CreateProjectRequest,
    HistoryOut,
    OpenProjectRequest,
    ProjectResponse,
    RecoverProjectRequest,
    RecoveryResponse,
    SaveAsRequest,
    SaveStatusResponse,
    SettingsResponse,
    UpdateSettingsRequest,
    absolute_path,
)

router = APIRouter(prefix="/project")


def session_of(request: Request) -> ProjectSession:
    session: ProjectSession = request.app.state.project_session
    return session


def run_session_action[R](action: Callable[[], R]) -> R:
    """Map session and file errors to HTTP status codes."""
    try:
        return action()
    except (SessionStateError, ProjectInUseError, HistoryError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ProjectFileError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def project_response(opened: Opened) -> ProjectResponse:
    return ProjectResponse(
        path=str(opened.path),
        project=opened.project,
        code_label=opened.project.settings.code_label(),
        notice=opened.notice,
        history=HistoryOut(
            can_undo=opened.history.can_undo,
            can_redo=opened.history.can_redo,
            undo_label=opened.history.undo_label,
            redo_label=opened.history.redo_label,
            model_revision=opened.history.model_revision,
        ),
    )


@router.post("/create")
def post_create(body: CreateProjectRequest, request: Request) -> ProjectResponse:
    """Create a new project file and open it.

    The path must not exist unless `overwrite`; replacing the open project or one open in
    another window is 409.
    """
    session = session_of(request)
    path = Path(body.path)
    return project_response(
        run_session_action(lambda: session.create(path, body.settings, body.overwrite))
    )


@router.post("/open")
def post_open(body: OpenProjectRequest, request: Request) -> ProjectResponse:
    """Open a project file. `notice` explains a crash recovery or a backup fallback."""
    session = session_of(request)
    return project_response(run_session_action(lambda: session.open(Path(body.path))))


@router.post("/save")
def post_save(request: Request) -> ProjectResponse:
    """Write the open project to its file; returns it with the new `modified` time."""
    session = session_of(request)

    def save() -> Opened:
        with session.lock:
            session.save()
            return session.current()

    return project_response(run_session_action(save))


@router.post("/save-as")
def post_save_as(body: SaveAsRequest, request: Request) -> ProjectResponse:
    """Save the open project to a new file and continue there (spec 3.5g-1, founder).

    The new path must not exist unless `overwrite`; a file open in another window is 409.
    The old file stays as last saved and is unlocked; autosave and backups follow the new
    file.
    """
    session = session_of(request)
    path = Path(body.path)
    return project_response(run_session_action(lambda: session.save_as(path, body.overwrite)))


@router.get("/current")
def get_current(request: Request) -> ProjectResponse | None:
    """The open project, or null (the UI asks after a reload)."""
    session = session_of(request)
    with session.lock:
        if session.path is None:
            return None
        return project_response(session.current())


@router.post("/settings")
def post_settings(body: UpdateSettingsRequest, request: Request) -> SettingsResponse:
    """Replace the project settings (autosaved). A design-affecting change (code, edition,
    materials of the chosen code, covers, bar mark) marks every designed result out of date.
    """
    session = session_of(request)

    def update() -> SettingsResponse:
        with session.lock:
            marked = session.update_settings(body.settings)
            opened = project_response(session.current())
        return SettingsResponse(**dict(opened), marked_out_of_date=marked)

    return run_session_action(update)


@router.post("/close")
def post_close(request: Request) -> CloseProjectResponse:
    """Save pending changes, snapshot if saved since the last one, release the lock.

    422 (project still open) if the pending changes cannot be saved.
    """
    return CloseProjectResponse(closed=run_session_action(session_of(request).close))


@router.get("/status")
def get_status(request: Request) -> SaveStatusResponse:
    """Autosave state of the open project; polled by the status bar."""
    status = session_of(request).status()
    return SaveStatusResponse(state=status.state, saved_at=status.saved_at, message=status.message)


@router.get("/recovery")
def get_recovery(path: str = Query(min_length=1, max_length=4096)) -> RecoveryResponse:
    """Lock state and snapshots of a project file, for the start screen's Recover offer."""
    file = Path(run_session_action(lambda: absolute_path(path)))
    info = run_session_action(lambda: ProjectSession.recovery_info(file))
    backups = [BackupOut(name=b.path.name, saved_at=b.saved_at) for b in info.backups]
    return RecoveryResponse(lock=info.lock, backups=backups)


@router.post("/recover")
def post_recover(body: RecoverProjectRequest, request: Request) -> ProjectResponse:
    """Replace the project file with a snapshot (newest valid one by default) and open it."""
    session = session_of(request)
    return project_response(
        run_session_action(lambda: session.recover(Path(body.path), body.backup))
    )
