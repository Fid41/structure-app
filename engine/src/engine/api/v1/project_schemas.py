"""Request and response models for /api/v1/project (spec 08 steps 1-2).

The project travels as the engine's own model, in internal units (N, mm, MPa): it is the
stored record, not a form. Spec 09 editing commands take display units and the engine
converts them (founder).
"""

from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from engine.io.errors import ProjectFileError
from engine.io.lock import LockState
from engine.io.session import SaveState
from engine.model.project import Project
from engine.model.settings import ProjectSettings


def absolute_path(value: str) -> str:
    if not Path(value).is_absolute():
        raise ProjectFileError("path must be absolute")
    return value


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectPathRequest(_Request):
    """An absolute `.mtsd` path, as chosen in the native Open/Save dialog (spec 08 step 3)."""

    path: str = Field(min_length=1, max_length=4096)

    @field_validator("path")
    @classmethod
    def _absolute(cls, value: str) -> str:
        try:
            return absolute_path(value)
        except ProjectFileError as error:
            raise ValueError(str(error)) from None


class CreateProjectRequest(ProjectPathRequest):
    settings: ProjectSettings = ProjectSettings()
    # True only after the native Save dialog confirmed replacing an existing file (step 3).
    overwrite: bool = False


class UpdateSettingsRequest(_Request):
    settings: ProjectSettings


class OpenProjectRequest(ProjectPathRequest):
    pass


class SaveAsRequest(ProjectPathRequest):
    # True only after the native Save dialog confirmed replacing an existing file.
    overwrite: bool = False


class RecoverProjectRequest(ProjectPathRequest):
    backup: str | None = Field(default=None, max_length=255)  # file name; None = newest valid


class HistoryOut(BaseModel):
    """Undo / redo state for the Edit menu and Ctrl+Z / Ctrl+Y ("Undo Add storey S1")."""

    can_undo: bool
    can_redo: bool
    undo_label: str | None
    redo_label: str | None
    model_revision: int  # changes with every model edit, undo and redo (not view changes)


class ProjectResponse(BaseModel):
    path: str
    project: Project
    code_label: str  # short code name for the top bar badge, as on the calc sheet header
    notice: str | None = None  # crash recovery or backup fallback, shown to the user
    history: HistoryOut


class SettingsResponse(ProjectResponse):
    marked_out_of_date: int  # results made out of date by this change


class CloseProjectResponse(BaseModel):
    closed: bool  # false when no project was open


class SaveStatusResponse(BaseModel):
    """For the status bar: "Saving…" (pending, saving), "Saved ✓ <time>", or the error."""

    state: SaveState  # closed | saved | pending | saving | error
    saved_at: AwareDatetime | None = None
    message: str | None = None


class BackupOut(BaseModel):
    name: str
    saved_at: AwareDatetime


class RecoveryResponse(BaseModel):
    lock: LockState  # none | in_use | crashed
    backups: list[BackupOut]  # newest first
