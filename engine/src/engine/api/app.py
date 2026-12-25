"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

import engine
from engine.api.auth import TokenAuthMiddleware
from engine.api.cors import add_cors
from engine.api.v1 import (
    bbs,
    beam_results,
    column_loads,
    column_results,
    commands,
    dev,
    drawings,
    foundation_results,
    grids_storeys,
    health,
    history,
    jobs,
    loads,
    notes,
    project,
    quick_beam,
    reports,
    results,
    slab_results,
    underlays,
    validation,
)
from engine.io.session import ProjectSession

API_V1_PREFIX = "/api/v1"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    # Server stopping: save pending changes and release the project lock (spec 08 step 2).
    session: ProjectSession = app.state.project_session
    session.shutdown()


def create_app(token: str, *, dev_routes: bool = False) -> FastAPI:
    """Build the engine API. Every route requires the given session token.

    `dev_routes` mounts the development-only routes under /api/v1/dev.
    """
    if not token:
        raise ValueError("Engine token must not be empty")
    app = FastAPI(title="Structure App Engine", version=engine.__version__, lifespan=_lifespan)
    app.add_middleware(TokenAuthMiddleware, token=token)
    add_cors(app)  # outermost: preflight is answered before the token check
    app.include_router(health.router, prefix=API_V1_PREFIX)
    app.include_router(quick_beam.router, prefix=API_V1_PREFIX)
    app.include_router(reports.router, prefix=API_V1_PREFIX)
    app.include_router(project.router, prefix=API_V1_PREFIX)
    app.include_router(grids_storeys.router, prefix=API_V1_PREFIX)
    app.include_router(history.router, prefix=API_V1_PREFIX)
    app.include_router(commands.router, prefix=API_V1_PREFIX)
    app.include_router(underlays.router, prefix=API_V1_PREFIX)
    app.include_router(validation.router, prefix=API_V1_PREFIX)
    app.include_router(column_results.router, prefix=API_V1_PREFIX)
    app.include_router(foundation_results.router, prefix=API_V1_PREFIX)
    app.include_router(loads.router, prefix=API_V1_PREFIX)
    app.include_router(results.router, prefix=API_V1_PREFIX)
    app.include_router(column_loads.router, prefix=API_V1_PREFIX)
    app.include_router(beam_results.router, prefix=API_V1_PREFIX)
    app.include_router(bbs.router, prefix=API_V1_PREFIX)
    app.include_router(drawings.router, prefix=API_V1_PREFIX)
    app.include_router(slab_results.router, prefix=API_V1_PREFIX)
    app.include_router(jobs.router, prefix=API_V1_PREFIX)
    app.include_router(notes.router, prefix=API_V1_PREFIX)
    app.state.project_session = ProjectSession()
    if dev_routes:
        app.include_router(dev.router, prefix=API_V1_PREFIX)
    return app
