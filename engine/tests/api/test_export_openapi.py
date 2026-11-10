"""OpenAPI export, and that the UI's committed copy matches the current engine."""

import json
from pathlib import Path

from engine.api.export_openapi import main, openapi_schema

REPO_ROOT = Path(__file__).resolve().parents[3]
COMMITTED_SCHEMA = REPO_ROOT / "ui" / "src" / "api" / "generated" / "openapi.json"


def test_export_writes_schema_with_health_route(tmp_path: Path) -> None:
    out = tmp_path / "nested" / "openapi.json"
    main(["--out", str(out)])
    schema = json.loads(out.read_text(encoding="utf-8"))
    assert "/api/v1/health" in schema["paths"]
    assert "HealthResponse" in schema["components"]["schemas"]


def test_export_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    main(["--out", str(first)])
    main(["--out", str(second)])
    assert first.read_bytes() == second.read_bytes()


def test_committed_ui_schema_is_up_to_date() -> None:
    # Compare parsed JSON, so git's CRLF conversion on Windows checkouts cannot break the check.
    committed = json.loads(COMMITTED_SCHEMA.read_text(encoding="utf-8"))
    assert committed == openapi_schema(), "Engine API changed: run `npm run api:generate`"
