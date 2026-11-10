"""Per-session token check: every request must carry the token Electron generated."""

import secrets

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

TOKEN_HEADER = "X-Engine-Token"


class TokenAuthMiddleware(BaseHTTPMiddleware):
    """Reject any request whose X-Engine-Token header does not match the session token."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        super().__init__(app)
        self._token = token

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        supplied = request.headers.get(TOKEN_HEADER, "")
        if not secrets.compare_digest(supplied.encode(), self._token.encode()):
            return JSONResponse(
                status_code=401, content={"detail": "Invalid or missing engine token"}
            )
        return await call_next(request)
