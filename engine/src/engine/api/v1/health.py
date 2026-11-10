"""Health endpoint: lets the desktop app know the engine is up."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

import engine

router = APIRouter()


class HealthResponse(BaseModel):
    """Engine liveness and package version."""

    status: Literal["ok"]
    version: str


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Report that the engine is running, with its package version."""
    return HealthResponse(status="ok", version=engine.__version__)
