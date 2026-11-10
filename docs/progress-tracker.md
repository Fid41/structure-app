# Progress Tracker

| Unit | Title | Status | Date | Notes |
|---|---|---|---|---|
| 0.1 | Repository and tooling | done | 2026-11-10 | npm workspaces (ui, app) + engine venv. lint/typecheck/test green, zero warnings. TypeScript pinned ~6.0 (typescript-eslint 8.72 doesn't support TS 7). |
| 0.2 | Engine health endpoint | done | 2026-11-10 | `python -m engine --port --token`, binds 127.0.0.1 only. Token middleware (401) on every route incl. /openapi.json. `GET /api/v1/health`. 14 pytest tests; live curl check 200/401. Deps: fastapi, uvicorn, pydantic; dev: httpx2. |

Status values: `not started` · `in progress` · `done` · `blocked`

## Open VERIFY items

| Unit | Item | Resolved? |
|---|---|---|
| | | |

## Decisions log

| Date | Decision | Reason |
|---|---|---|
| 2026-11-10 | Engine package lives at `engine/src/engine/` (src layout); tests in `engine/tests/` | `pyproject.toml` sits in `/engine`; src layout stops tests importing the package by accident. `code-standards.md` §7 updated. |
| 2026-11-10 | Engine venv at `engine/.venv`; root scripts call it via `scripts/py.mjs` | One cross-platform way to run ruff/mypy/pytest from `npm run …` |
| 2026-11-10 | TypeScript pinned to `~6.0` | typescript-eslint peer range is `<6.1.0` |
| 2026-11-10 | Tailwind v4 via `@tailwindcss/vite` | Current major; no PostCSS config needed |
| 2026-11-10 | Test client uses `httpx2`, not `httpx` | Starlette 1.10 deprecates `httpx` in `TestClient`; the warning fails pytest (`filterwarnings = error`) |
| 2026-11-10 | Token required on all routes, including `/docs` and `/openapi.json` | Safer default; unit 0.4 exports the schema in-process via `app.openapi()` |
