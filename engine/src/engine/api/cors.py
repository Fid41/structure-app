"""CORS for the renderer: it calls the engine from file:// (built app) or the Vite dev server."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from engine.api.auth import TOKEN_HEADER

# file:// pages send Origin "null"; the Vite dev server runs on localhost:5173.
ALLOWED_ORIGINS = ("null", "http://localhost:5173")


def add_cors(app: FastAPI) -> None:
    """Allow the renderer's origins. Must be added after the token middleware so it runs first
    and answers preflight (OPTIONS) requests, which browsers send without custom headers."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(ALLOWED_ORIGINS),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[TOKEN_HEADER, "Content-Type"],
    )
