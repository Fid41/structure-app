# Progress Tracker

| Unit | Title | Status | Date | Notes |
|---|---|---|---|---|
| 0.1 | Repository and tooling | done | 2026-11-10 | npm workspaces (ui, app) + engine venv. lint/typecheck/test green, zero warnings. TypeScript pinned ~6.0 (typescript-eslint 8.72 doesn't support TS 7). |
| 0.2 | Engine health endpoint | done | 2026-11-10 | `python -m engine --port --token`, binds 127.0.0.1 only. Token middleware (401) on every route incl. /openapi.json. `GET /api/v1/health`. 14 pytest tests; live curl check 200/401. Deps: fastapi, uvicorn, pydantic; dev: httpx2. |
| 0.3 | Electron launches the engine | done | 2026-11-10 | Main picks free port + 32-byte token, spawns `engine/.venv` Python, polls health (15 s, error dialog). Port/token via preload `contextBridge` + IPC (sandbox, contextIsolation on). Kill: window close, before-quit, exit, uncaughtException (`taskkill /T /F` on Windows: venv python.exe is a launcher with a child). Engine `--exit-on-stdin-close` watchdog covers a hard kill. Engine CORS for origins `null` + Vite dev. UI status line. Manual: connected ✓, clean close and hard kill leave no python process. Tests: app 9, ui 5, pytest 24. |
| 0.4 | Generated API client | done | 2026-11-10 | `npm run api:generate`: `python -m engine.api.export_openapi` (in-process, sorted JSON) → `ui/src/api/generated/openapi.json` → openapi-typescript → `schema.ts` (both committed, ignored by eslint/prettier). Thin wrapper `ui/src/api/client.ts` (`engineGet`, typed paths + 200 body, `EngineRequestError`). Health status line uses it; hand-written fetch removed. pytest drift test fails if committed schema is stale. Tests: ui 9, app 9, pytest 27. Known issue: `/app` vitest also picks up stale `app/dist/*.test.js` after a build. Fix pending approval. |
| 0.5 | Design system and app shell | done | 2026-11-10 | Step 1 of spec 01 done: tokens as CSS vars (`--token-*`, light on `:root`, dark on `[data-theme="dark"]`) mapped to Tailwind via `@theme inline` in `ui/src/index.css` (only file with hex). `ThemeProvider` (light default / dark / system, `localStorage` key `ui.theme`, safe fallback). Inter + JetBrains Mono bundled via fontsource (12 woff2 in dist, no external URLs). Tests: theme 7, no-raw-hex scan 1; ui 17, app 9, pytest 27. Step 2a done: Button, IconButton, Input (unit suffix), NumberInput (rejects non-numeric, min/max flagged not clamped), Select, Checkbox, StatusBadge (glyph + label + colour, override-fail hatch) in `ui/src/components/`; dev page at `#/dev/components` (dev builds only, absent from prod bundle) showing light and dark side by side. Theme tokens now scope on any `[data-theme]` element. Dep: lucide-react. Tokens `on-accent` and `danger` added, light accent darkened to #0B7373 (ui-context.md §2 updated); contrast test enforces AA. Step 2b done: Panel, Table (numeric cols right-aligned mono, empty state), Tabs/Modal/Tooltip (Radix via `radix-ui`), Toast (own provider; info auto-closes 5 s, error stays, error uses `danger`), Drawer (non-modal, no focus trap, Esc inside closes). Providers in `main.tsx` (+ `test/AppProviders.tsx`). Dev page has a page theme switch for portalled overlays. Temporary dev-only "Components" link on the main screen (`App.tsx`) — **remove in step 3**. Tests: ui 67, app 9, pytest 27. Step 3a done: shell in `ui/src/features/shell/`: AppShell, TopBar ("Untitled project", "No code" badge, disabled storey Select, disabled Validate/Analyse/Design/Re-run out-of-date/PDF), Sidebar (8 sections, collapses to icons with tooltips + accessible names), CanvasArea placeholder, StatusBar (✗ Errors · ⟳ Out of date · ✗ Fails · autosave placeholder, EngineStatus moved here), errors BottomDrawer (reuses `Drawer`, toggled from status bar). Ctrl+B toggles sidebar. Zustand `layoutStore` persists sidebar state to `localStorage` `ui.layout` (validated on load, safe if storage blocked/corrupt). Temporary Components link removed; dev page still at `#/dev/components`. Dep: zustand. Step 3b done: CalcPanel (default open, 360 px), resize handle is a `separator` with aria-value* — pointer drag on left edge (live width, saved on release) and keyboard (←/→ 16 px, Home/End = 280/640); width clamped 280–640 in the store and on load. Collapses to a rail with an expand button. Ctrl+J toggles. Open state + width persist in `ui.layout`. Tests: ui 89, app 9, pytest 27. Follow-up (3772ada): dev-only CSP plugin `ui/devCsp.ts` allows inline styles under `npm run dev` (prod CSP unchanged), header ThemeToggle, sidebar tooltips. `/check-spec 01` (2026-11-10): lint, typecheck, test green (ui 96, app 9, pytest 27). ✓ no raw hex (`noRawHex.test.ts` + grep: hex only in `ui/src/index.css`). ✓ status icon + label (`StatusBadge.test.tsx`). ✓ sidebar + calc panel collapse/resize/restore (`layoutStore`, `Sidebar`, `CalcPanel` tests). ✓ tracker updated. Fonts: build bundles 12 woff2, no external URLs in built CSS. Manual checks passed (founder, 2026-11-10): light/dark visual on dev page, layout restored after Electron restart, fonts load with Wi-Fi off. |
| 1.1 | Calc trace types | done | 2026-11-10 | Spec 02 step 1. `engine/calc_trace/`: frozen dataclasses `Check`, `CalcStep`, `Suggestion`, `DesignResult` (`types.py`); `DesignResult.from_steps` derives status, `__post_init__` rejects a status that contradicts the checks. `trace.step(...)` fills a `{name}` template via `format_number` (4 s.f., trailing zeros stripped, engineering notation outside 1e-3 ≤ \|x\| < 1e6) and computes check status from value/limit/comparator. Pydantic mirrors in `schemas.py` (`from_domain`/`to_domain`). `CalcTraceError(ValueError)`. `GET /api/v1/dev/sample-trace` mounted only with `create_app(..., dev_routes=True)` / CLI `--dev`; not in exported OpenAPI, TS client unchanged. Electron does not pass `--dev` yet. Ruff: `×` allowed as confusable. Tests: ui 96, app 9, pytest 83. |

Status values: `not started` · `in progress` · `done` · `blocked`

## Open VERIFY items

| Unit | Item | Resolved? |
|---|---|---|
| | | |

## Open items

| Raised in | For | Item | Resolved? |
|---|---|---|---|
| 1.1 | Spec 05 (calc panel), spec 06 (PDF calc sheet) | Display must show engineering notation as a power of ten (185 × 10⁶, not 185e6) with units. `CalcStep.substituted` currently uses the plain-text form from `format_number` (e.g. `185e6`). | No |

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
| 2026-11-10 | Tokens mapped with Tailwind v4 `@theme inline` in `ui/src/index.css`, not `tailwind.config` | Tailwind v4 has no config file; raw values live as `--token-*` so the theme vars never reference themselves |
| 2026-11-10 | Fonts from `@fontsource-variable/inter` and `@fontsource-variable/jetbrains-mono` | OFL, woff2 bundled by Vite into dist; works offline under the existing CSP |
| 2026-11-10 | Theme preference stored in `localStorage` (`ui.theme`) | Persists in Electron; a proper app-settings file can replace it with spec 08 |
| 2026-11-10 | Status colours use the same hex in light and dark; "not designed" = `text-muted` token | ui-context.md gives one value per status and only "grey" for not designed; no new colour invented |
| 2026-11-10 | Spec 01 step 2 split into 2a (form controls + StatusBadge + dev page) and 2b (Panel, Table, Tabs, Modal, Tooltip, Toast, Drawer) | ~900 lines in one step exceeds the 400-line rule |
| 2026-11-10 | NumberInput flags out-of-range values and does not emit them; never clamps | The UI must not silently change an engineer's input |
| 2026-11-10 | Dev components page is a hash route behind `import.meta.env.DEV`, no router dependency | Keeps it out of production builds without adding a library |
| 2026-11-10 | New tokens `on-accent` (#FFFFFF / #0F1316) and `danger` (#B42318 / #F04438); light accent #0F8C8C → #0B7373 | Founder decision: white on old accent was 4.08:1 (fails AA), now 5.65:1. Fail red stays status-only |
| 2026-11-10 | Danger button fill uses `on-accent` text | Passes AA on danger in both themes (6.57:1 / 4.97:1), checked by `contrast.test.ts`; avoids another token |
| 2026-11-10 | Raw-hex scan skips `*.test.ts(x)` files | Tests hold reference hex values; app code is still scanned |
| 2026-11-10 | Radix via the umbrella `radix-ui` package (Dialog, Tabs, Tooltip only) | One dependency; tree-shaken. Toast and Drawer hand-built (small; Drawer must be non-modal) |
| 2026-11-10 | Modal and Tooltip portal to `<body>` and follow the app theme, not a local `data-theme` scope | Overlays always match the app; dev page checks them with its page theme switch |
| 2026-11-10 | Spec 01 step 3 split into 3a (shell, sidebar, status bar, drawer, Ctrl+B) and 3b (calc panel resize, Ctrl+J) | ~650 lines in one step exceeds the 400-line rule |
| 2026-11-10 | Zustand (v5) for UI layout state, with its `persist` middleware over a try/catch `localStorage` wrapper, key `ui.layout` | Named in spec 01 §4 and code-standards §4; persist is built in, no extra dependency |
| 2026-11-10 | Only layout preferences persist (sidebar now, calc panel in 3b); errors drawer open state does not | Spec asks only sidebar and calc panel to remember state |
| 2026-11-10 | Calc panel open by default with an empty-state message; collapsed state shows a 40 px rail with an expand button | Keeps the panel discoverable before element selection exists (spec 05); a fully hidden panel would only be reachable by Ctrl+J |
| 2026-11-10 | `DesignResult.steps`/`suggestions` are tuples; `reinforcement` is `dict[str, float \| str]` until typed per element | Frozen records stay truly immutable; mypy --strict rejects a bare `dict`. API models use lists |
| 2026-11-10 | `DesignResult` status is derived from step checks and validated on construction | Spec: status = fail if any step check fails; a result can never say pass over a failing step |
| 2026-11-10 | Check status computed by `trace.step` from value, limit and comparator; `==` is exact | The shown status always matches the shown numbers |
| 2026-11-10 | Substituted numbers: 4 s.f., trailing zeros stripped, engineering notation (185e6) outside 1e-3 ≤ \|x\| < 1e6 | "Consistent significant figures" in spec 02 step 1; display rule only |
| 2026-11-10 | Dev routes behind `create_app(dev_routes=True)` / `--dev`; off by default and in the OpenAPI export | Dev-only endpoint stays out of production and the generated client |
| 2026-11-10 | Ruff `allowed-confusables = ["×"]` | `×` is the multiplication sign in calc-trace formulas |
| 2026-11-10 | ~400-line split rule counts production code only; tests excluded (ai-workflow-rules.md §6) | Founder decision after unit 1.1: thorough tests are encouraged and should not force a split |
