# Code Standards

## 1. General
- Small, focused files and functions. One responsibility each.
- Names say what something is, including **units** where a number has one: `span_mm`, `load_kN_per_m`, `fcu_MPa`.
- No magic numbers. Code constants live in the code module with a clause reference.
- Delete dead code; don't comment it out.
- Every pull request or change leaves the tests green.

## 2. Python engine
- Python 3.12+, full type hints, **mypy --strict** passes.
- Formatting and linting: **ruff** (format + lint). No warnings.
- Tests: **pytest**. Coverage target: 90%+ on `codes/`, `design/`, `analysis/`, `detailing/`.
- Engineering functions are **pure**: inputs in, result out, no I/O, no global state.
- Use dataclasses (frozen where possible) or Pydantic models for inputs and results. API schemas use Pydantic.
- Internal units are N, mm and MPa. Convert only at the API boundary.
- **Every design check must emit a `CalcStep`** with `clause`, `formula`, `substituted`, `value`, `unit` and `check`. A check without a CalcStep is a bug.
- Code-specific logic lives **only** in `codes/bs8110/` or `codes/ec2/`, behind the `DesignCode` interface.
- Steel design strength is always `fy / code.gamma_m(GammaMPurpose.STEEL)`. Never hard-code `0.87 fy`, `0.95 fy` or `fy / 1.15`; the factor depends on the code and edition. A scan test enforces this.
- Errors: raise typed exceptions (`ModelValidationError`, `DesignInputError`). Never return `None` silently for a failed calc.

## 3. Engineering verification rules
- Every calc function has at least one **verification test** against a published worked example, for instance Mosley & Bungey, Reynolds's handbook, Concrete Centre worked examples, IStructE manuals, or the founder's checked Excel sheets.
- The test cites its source in a comment: book, edition, page, example number.
- Tolerance: within **2%** of the reference unless rounding in the source justifies more (document why).
- Edge cases each get tests: minimum steel, maximum steel, K > K′ (compression steel), shear above the maximum limit, deflection failure, zero load, very short and very long spans.
- Never change a formula or a constant without updating its clause reference and re-running the verification tests.

## 4. TypeScript / React UI
- TypeScript **strict** mode. No `any` (use `unknown` and narrow it).
- ESLint + Prettier, with no warnings.
- Function components and hooks only.
- State: a small store (Zustand) for UI state. Engine data goes through a typed API client generated from the engine's OpenAPI schema.
- **No engineering maths in the UI**, not even "quick" conversions beyond display formatting.
- Styling: Tailwind with design tokens from `ui-context.md`. No inline hex colours.
- Components: `components/` (generic), `features/<feature>/` (canvas, loads, calc-panel, drawings, reports).
- Tests: Vitest + React Testing Library for components, Playwright for key end-to-end flows.

## 5. API contract
- REST/JSON on localhost. Versioned under `/api/v1/`.
- Requests and responses are Pydantic models, and the OpenAPI schema is exported for the TS client.
- Long tasks (analysis, design of the whole building) return a job ID. The UI polls or subscribes for progress.

## 6. Git
- Solo workflow: commit after every step on main. Branches only for risky experiments.
- Commit messages: `unit 3.2: add pattern loading to beam solver`.
- Commit only when all tests pass.

## 7. Folder layout

```
/app            Electron main + preload
/ui             React + TS + Tailwind
/engine         Python project (pyproject.toml, .venv)
  /src/engine   the `engine` package
    /model /validation /loads /analysis /codes/bs8110 /codes/ec2
    /design /detailing /drawings /reports /io /calc_trace /api
  /tests        unit + verification tests (mirrors package)
/scripts        repo helper scripts
/docs           these documents
```
