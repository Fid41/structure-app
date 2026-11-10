# Structure App

Desktop RC structural design app (BS 8110 / EC2). Electron + React/TS/Tailwind UI, Python FastAPI engine.
See `docs/` for the project overview, architecture, standards and specs.

## Layout

```
/app     Electron main + preload (TypeScript)
/ui      React + TypeScript + Vite + Tailwind
/engine  Python engine package (src/engine, tests/)
/docs    Project docs and feature specs
/scripts Repo helper scripts
```

## Prerequisites

- Node.js 22+ and npm
- Python 3.12+

## Setup

```sh
# JS/TS workspaces (ui, app) and root tooling
npm install

# Python engine: virtualenv must live at engine/.venv (the root scripts use it)
cd engine
python -m venv .venv
# Windows
.venv\Scripts\python -m pip install -e ".[dev]"
# macOS / Linux
.venv/bin/python -m pip install -e ".[dev]"
cd ..
```

## Quality checks (run from the repo root)

```sh
npm run lint        # ESLint, Prettier check, ruff check + ruff format --check
npm run typecheck   # tsc (ui, app) + mypy --strict (engine)
npm run test        # Vitest (ui) + pytest (engine)
npm run format      # Prettier write + ruff format
```

All three checks must pass with zero errors and zero warnings.

## Run the app

```sh
npm run build -w ui     # build the UI into ui/dist
npm run start -w app    # compile Electron main/preload and launch
```

UI only, in a browser: `npm run dev -w ui`.

Engine only (from `/engine`): `.venv\Scripts\python -m engine --port 8765 --token <any>`.
It listens on `127.0.0.1` only, and every request needs the header `X-Engine-Token: <token>`.
Check it with `GET http://127.0.0.1:8765/api/v1/health`.

TypeScript is pinned to `~6.0` because typescript-eslint does not yet support TypeScript 7.
