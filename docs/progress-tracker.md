# Progress Tracker

| Unit | Title | Status | Date | Notes |
|---|---|---|---|---|
| 0.1 | Repository and tooling | done | 2026-11-10 | npm workspaces (ui, app) + engine venv. lint/typecheck/test green, zero warnings. TypeScript pinned ~6.0 (typescript-eslint 8.72 doesn't support TS 7). |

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
