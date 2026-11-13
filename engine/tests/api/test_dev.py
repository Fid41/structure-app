"""GET /api/v1/dev/sample-trace: dev-only, token protected, returns a DesignResult."""

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.calc_trace.schemas import DesignResultModel

TOKEN = "test-token-123"
URL = "/api/v1/dev/sample-trace"


def test_sample_trace_returns_design_result() -> None:
    client = TestClient(create_app(TOKEN, dev_routes=True))
    response = client.get(URL, headers={TOKEN_HEADER: TOKEN})
    assert response.status_code == 200
    result = DesignResultModel.model_validate(response.json()).to_domain()
    assert result.status == "fail"
    assert [s.check.status for s in result.steps if s.check] == ["pass", "fail"]
    assert result.steps[0].substituted == "K = 185 × 10⁶ / (300 × 540² × 30)"
    assert len(result.suggestions) == 1


def test_sample_trace_requires_token() -> None:
    client = TestClient(create_app(TOKEN, dev_routes=True))
    assert client.get(URL).status_code == 401


def test_sample_trace_absent_without_dev_routes() -> None:
    client = TestClient(create_app(TOKEN))
    assert client.get(URL, headers={TOKEN_HEADER: TOKEN}).status_code == 404


def test_dev_route_not_in_exported_schema() -> None:
    assert URL not in create_app(TOKEN).openapi()["paths"]
