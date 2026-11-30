# Project rules for Claude Code

This is a desktop RC structural design app (Electron + React/TS/Tailwind UI, Python FastAPI engine).

## Always loaded context
@docs/project-overview.md
@docs/architecture-context.md
@docs/code-standards.md
@docs/ai-workflow-rules.md
@docs/ui-context.md
@docs/progress-tracker.md

## How we work
- Work comes from feature specs in `docs/specs/`. Do **only** the step named in the prompt.
- Plan first: list files you will create/change and how you'll meet "Check when done"; flag any change to a shared interface (e.g. `DesignCode`, `AnalysisClauses`, API schemas). Wait for approval before editing.
- Keep diffs small. No refactors outside the step. No new dependencies without asking.
- Track production lines as you go (tests excluded): format each file right after writing it, then count the formatted file. At 700, stop and report before continuing.
- Never put engineering calculations in the UI.
- Never invent a code clause, table value or coefficient. Write `# VERIFY: <what>` and report it.
- Never change an expected value in an engineering test to make it pass. Stop and report instead.
- After each step: run `npm run lint`, `npm run typecheck`, `npm run test` (and `pytest`, `mypy`, `ruff` in /engine), show results, update `docs/progress-tracker.md`, and suggest a commit message `unit X.Y: <summary>`.
- After any real-app check, stop every process you started (Vite, Electron, the engine) and confirm port 5173 is free. Stopping a background shell may leave its child running: check the processes and the port, and stop only what you started.
