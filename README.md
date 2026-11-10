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
npm run test        # Vitest (ui, app) + pytest (engine)
npm run format      # Prettier write + ruff format
```

All three checks must pass with zero errors and zero warnings.

## Run the app

```sh
npm run dev             # from the repo root: ui dev server + Electron + engine
```

`npm run dev` (`scripts/dev.mjs`) starts the Vite dev server on `http://localhost:5173`, waits for it,
then launches Electron pointed at it (`VITE_DEV_SERVER_URL`). It clears `ELECTRON_RUN_AS_NODE` for
you, so it works from the VS Code terminal. Closing the app window stops the dev server; Ctrl+C stops
everything.

Against the built UI instead of the dev server:

```sh
npm run build -w ui     # build the UI into ui/dist
npm run start -w app    # compile Electron main/preload and launch
```

The app starts the engine itself (`engine/.venv` Python, `python -m engine`) on a free port with a
random token, waits for `/api/v1/health`, and kills it when the app closes. The engine also exits on
its own if the app dies (`--exit-on-stdin-close`). The status line shows "Engine connected".

If Electron starts as plain Node (`app` is undefined), your shell has `ELECTRON_RUN_AS_NODE=1` set
(the VS Code terminal does this). `npm run dev` clears it; for `npm run start -w app`, unset it first.

UI only, in a browser: `npm run dev -w ui` (shows "Engine not responding": there is no Electron bridge).

Engine only (from `/engine`): `.venv\Scripts\python -m engine --port 8765 --token <any>`.
It listens on `127.0.0.1` only, and every request needs the header `X-Engine-Token: <token>`.
Check it with `GET http://127.0.0.1:8765/api/v1/health`.

TypeScript is pinned to `~6.0` because typescript-eslint does not yet support TypeScript 7.

## Engine API client

The UI talks to the engine only through types generated from the engine's OpenAPI schema.

```sh
npm run api:generate
```

This exports the schema in-process (`python -m engine.api.export_openapi`, no server needed) to
`ui/src/api/generated/openapi.json`, then runs openapi-typescript to write
`ui/src/api/generated/schema.ts`. Run it after any change to an engine route or request/response
model, and commit both files. Never edit them by hand. `pytest` fails if the committed schema is out
of date.

Call the engine with the thin wrapper in `ui/src/api/client.ts`, e.g. `engineGet("/api/v1/health")`.
It only accepts paths in the schema, returns the typed response body, and adds the base URL and
`X-Engine-Token` from the Electron preload.

openapi-typescript needs TypeScript 5, so it lives in its own workspace (`scripts/api-gen`) with a
private TypeScript 5.9 copy. The rest of the repo stays on TypeScript 6.0.
