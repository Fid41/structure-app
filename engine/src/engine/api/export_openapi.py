"""Write the engine's OpenAPI schema to a file: python -m engine.api.export_openapi --out <path>.

Builds the app in-process; no server is started and no network is used.
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from engine.api.app import create_app

# The schema does not depend on the session token; any non-empty value builds the app.
_EXPORT_TOKEN = "openapi-export"


def openapi_schema() -> dict[str, Any]:
    """The engine's OpenAPI schema as a dict."""
    return create_app(token=_EXPORT_TOKEN).openapi()


def openapi_json() -> str:
    """The schema as stable JSON text (sorted keys, LF line endings, trailing newline)."""
    return json.dumps(openapi_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_openapi(out_path: Path) -> None:
    """Write the schema JSON to out_path, creating parent folders."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(openapi_json(), encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m engine.api.export_openapi", description="Export the OpenAPI schema."
    )
    parser.add_argument("--out", type=Path, required=True, help="Output JSON file")
    write_openapi(parser.parse_args(argv).out)


if __name__ == "__main__":
    main()
