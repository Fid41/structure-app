"""Request and response models for /api/v1/project (spec 08 step 1).

The project travels as the engine's own model, in internal units (N, mm, MPa): it is the
stored record, not a form. Unit conversion for user input belongs to the editing commands
(specs 09-10).
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from engine.model.project import Project
from engine.model.settings import ProjectSettings


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectPathRequest(_Request):
    """An absolute `.mtsd` path, as chosen in the native Open/Save dialog (spec 08 step 3)."""

    path: str = Field(min_length=1, max_length=4096)

    @field_validator("path")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("path must be absolute")
        return value


class CreateProjectRequest(ProjectPathRequest):
    settings: ProjectSettings = ProjectSettings()


class OpenProjectRequest(ProjectPathRequest):
    pass


class ProjectResponse(BaseModel):
    path: str
    project: Project


class CloseProjectResponse(BaseModel):
    closed: bool  # false when no project was open
