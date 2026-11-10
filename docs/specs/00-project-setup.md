# 00 – Project Setup

> Build units: 0.1–0.4 · Depends on: nothing

## 1. Goal
Create the empty, working skeleton: repo, tooling, a Python engine that starts, an Electron app that launches it, and a typed connection between them. Nothing clever yet. Everything is connected and every quality tool runs.

## 2. Design
```
/app     Electron main + preload (TypeScript)
/ui      React + TS + Vite + Tailwind
/engine  Python package (FastAPI)
/docs    project docs + /docs/specs
```
- Electron's main process spawns the engine as a child process with `--port <random> --token <random>`.
- The engine listens on `127.0.0.1` only. Every request must carry header `X-Engine-Token`.
- The preload script passes the port and token to the UI safely (`contextBridge`), never through global Node access.
- The UI calls the engine through a **generated** TypeScript client built from the engine's OpenAPI schema.

## 3. Implementation

### Step 1: Repository and tooling (unit 0.1)
```
Create the monorepo folders /app, /ui, /engine, /docs (keep existing docs).
Engine: Python 3.12 package with pyproject.toml, ruff (lint+format), mypy --strict,
pytest. Add one trivial passing test.
UI: Vite + React + TypeScript strict + Tailwind, ESLint + Prettier, Vitest.
Add one trivial passing test.
App: Electron + TypeScript main/preload.
Add root scripts: `lint`, `typecheck`, `test` that run everything.
Add .gitignore and a README with setup commands.
All tools must run with zero errors and zero warnings.
```

### Step 2: Engine health endpoint (unit 0.2)
```
In /engine create the FastAPI app under engine/api/.
CLI entry: `python -m engine --port <int> --token <str>`; bind 127.0.0.1 only.
Middleware rejects requests without the correct X-Engine-Token header (401).
Add GET /api/v1/health → {"status":"ok","version":"<package version>"}.
Tests: health returns 200 with token, 401 without token.
```

### Step 3: Electron launches the engine (unit 0.3)
```
In /app main process: pick a free port, generate a random token, spawn the engine
(dev: python -m engine; prod path left as TODO for spec 27).
Poll /health until ready (timeout 15 s, clear error dialog if it fails).
Expose port + token to the renderer via preload contextBridge (contextIsolation on,
nodeIntegration off).
Kill the engine on app quit and on window close; also on main-process crash.
UI shows "Engine connected" or "Engine not responding".
```

### Step 4: Generated API client (unit 0.4)
```
Add a script that exports the engine's OpenAPI JSON and generates a typed TS client
into /ui/src/api/generated (use openapi-typescript + a thin fetch wrapper).
The wrapper injects base URL and X-Engine-Token from preload.
Replace any hand-written health call with the generated client.
Add `npm run api:generate` and document it in README.
```

## 4. Dependencies
- Specs: none
- Libraries: FastAPI, uvicorn, pydantic, pytest, ruff, mypy; React, Vite, Tailwind, ESLint, Prettier, Vitest; Electron, openapi-typescript

## 5. Scope limits
- No engineering code
- No UI design beyond a status line (that's spec 01)
- No installer or packaging (spec 27)
- No network access other than localhost

## 6. Check when done
- [ ] `lint`, `typecheck` and `test` pass with zero warnings
- [ ] `/api/v1/health` returns OK with the token and 401 without it
- [ ] Opening the app shows "Engine connected"
- [ ] Closing the app leaves **no** engine process running (check Task Manager)
- [ ] The UI uses only generated API types for the engine
- [ ] progress-tracker.md updated for units 0.1–0.4
