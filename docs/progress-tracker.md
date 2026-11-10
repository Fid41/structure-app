# Progress Tracker

| Unit | Title | Status | Date | Notes |
|---|---|---|---|---|
| 0.1 | Repository and tooling | done | 2026-11-10 | npm workspaces (ui, app) + engine venv. lint/typecheck/test green, zero warnings. TypeScript pinned ~6.0 (typescript-eslint 8.72 doesn't support TS 7). |
| 0.2 | Engine health endpoint | done | 2026-11-10 | `python -m engine --port --token`, binds 127.0.0.1 only. Token middleware (401) on every route incl. /openapi.json. `GET /api/v1/health`. 14 pytest tests; live curl check 200/401. Deps: fastapi, uvicorn, pydantic; dev: httpx2. |
| 0.3 | Electron launches the engine | done | 2026-11-10 | Main picks free port + 32-byte token, spawns `engine/.venv` Python, polls health (15 s, error dialog). Port/token via preload `contextBridge` + IPC (sandbox, contextIsolation on). Kill: window close, before-quit, exit, uncaughtException (`taskkill /T /F` on Windows: venv python.exe is a launcher with a child). Engine `--exit-on-stdin-close` watchdog covers a hard kill. Engine CORS for origins `null` + Vite dev. UI status line. Manual: connected ✓, clean close and hard kill leave no python process. Tests: app 9, ui 5, pytest 24. |
| 0.4 | Generated API client | done | 2026-11-10 | `npm run api:generate`: `python -m engine.api.export_openapi` (in-process, sorted JSON) → `ui/src/api/generated/openapi.json` → openapi-typescript → `schema.ts` (both committed, ignored by eslint/prettier). Thin wrapper `ui/src/api/client.ts` (`engineGet`, typed paths + 200 body, `EngineRequestError`). Health status line uses it; hand-written fetch removed. pytest drift test fails if committed schema is stale. Tests: ui 9, app 9, pytest 27. Known issue: `/app` vitest also picks up stale `app/dist/*.test.js` after a build. Fix pending approval. |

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
| 2026-11-10 | Engine CORS allows only `null` (file://) and `http://localhost:5173`; CORS runs outside the token check | Browser preflight carries no custom header; every real request still needs the token |
| 2026-11-10 | Engine accepts `--exit-on-stdin-close`; Electron always passes it | Engine must not outlive a hard-killed app |
| 2026-11-10 | Vitest added to `/app` (same version as `/ui`) | Unit tests for main-process engine helpers |
| 2026-11-10 | Token required on all routes, including `/docs` and `/openapi.json` | Safer default; unit 0.4 exports the schema in-process via `app.openapi()` |
| 2026-11-10 | openapi-typescript 7.13.0 lives in its own workspace `scripts/api-gen` with a private typescript 5.9.3 | Its peer range is `typescript ^5.x`; the repo is on 6.0. npm `overrides` cannot nest a peer dep, so it gets its own workspace |
| 2026-11-10 | Own thin fetch wrapper instead of `openapi-fetch` | Spec asks for a thin wrapper; avoids another dependency |
| 2026-11-10 | Schema drift test compares parsed JSON, not bytes | `core.autocrlf=true` would turn the committed file's line endings into CRLF |
