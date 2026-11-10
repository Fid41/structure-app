"""GET /api/v1/health and the X-Engine-Token check."""

import pytest
from fastapi.testclient import TestClient

import engine
from engine.api import create_app
from engine.api.auth import TOKEN_HEADER

TOKEN = "test-token-123"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(TOKEN))


def test_health_with_token_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={TOKEN_HEADER: TOKEN})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": engine.__version__}


def test_health_without_token_returns_401(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 401


def test_health_with_wrong_token_returns_401(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={TOKEN_HEADER: "wrong"})
    assert response.status_code == 401


def test_openapi_schema_requires_token(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 401


def test_create_app_rejects_empty_token() -> None:
    with pytest.raises(ValueError):
        create_app("")
