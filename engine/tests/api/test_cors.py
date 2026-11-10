"""CORS: the renderer (file:// or Vite dev) can reach the engine; the token still applies."""

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

TOKEN = "test-token-123"
HEALTH = "/api/v1/health"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def _preflight(client: TestClient, origin: str) -> dict[str, str]:
    response = client.options(
        HEALTH,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": TOKEN_HEADER,
        },
    )
    return {"status": str(response.status_code), **response.headers}


@pytest.mark.parametrize("origin", ["null", "http://localhost:5173"])
def test_preflight_from_renderer_origin_is_allowed(client: TestClient, origin: str) -> None:
    headers = _preflight(client, origin)
    assert headers["status"] == "200"
    assert headers["access-control-allow-origin"] == origin
    assert TOKEN_HEADER.lower() in headers["access-control-allow-headers"].lower()


def test_preflight_from_other_origin_is_refused(client: TestClient) -> None:
    headers = _preflight(client, "http://evil.example")
    assert headers["status"] == "400"
    assert "access-control-allow-origin" not in headers


def test_cross_origin_get_still_needs_token(client: TestClient) -> None:
    response = client.get(HEALTH, headers={"Origin": "null"})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == "null"


def test_cross_origin_get_with_token_succeeds(client: TestClient) -> None:
    response = client.get(HEALTH, headers={"Origin": "null", TOKEN_HEADER: TOKEN})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "null"
