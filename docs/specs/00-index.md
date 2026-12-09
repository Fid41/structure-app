# Feature Specs: Index

Each spec builds **one thing**. Do them in order. Every spec has the same six sections:

1. **Goal**: what this feature achieves and why
2. **Design**: how it works and what it looks like
3. **Implementation**: step-by-step prompts to paste into your AI coding tool
4. **Dependencies**: specs that must be finished first, plus libraries
5. **Scope limits**: what this spec must NOT do
6. **Check when done**: tick every box before moving on

## How to use a prompt

Start every AI session with this preamble, then paste **one step at a time**:

```
Read /docs/project-overview.md, /docs/architecture-context.md,
/docs/code-standards.md, /docs/ai-workflow-rules.md, /docs/ui-context.md,
/docs/progress-tracker.md and the spec named below.
Follow ai-workflow-rules.md strictly. Do only the step I give you.
When finished: run all tests, report results, list VERIFY items,
and update progress-tracker.md.
```

Never paste a whole spec at once. Finish a step, check it, commit, then move on to the next step.

## Spec list

| # | Spec | Build units | Milestone |
|---|---|---|---|
| 00 | `00-project-setup.md` | 0.1–0.4 | |
| 01 | `01-design-system.md` | 0.5 | |
| 02 | `02-calc-trace-and-code-layer.md` | 1.1–1.5 | |
| 03 | `03-beam-analysis-engine.md` | 2.1–2.2 | |
| 04 | `04-beam-design-bs8110.md` | 2.3–2.6 | |
| 05 | `05-quick-beam-and-calc-panel.md` | 2.7 | |
| 06 | `06-pdf-calc-sheet.md` | 2.8 | |
| 07 | `07-beam-design-ec2.md` | 2.9 | ✅ A |
| 08 | `08-project-file-and-autosave.md` | 3.1–3.3 | |
| 09 | `09-editor-grids-and-canvas.md` | 3.4–3.5 | |
| 10 | `10-editor-element-placement.md` | 3.6–3.8 | |
| 11 | `11-dxf-underlay.md` | 3.9 | |
| 12 | `12-model-validation.md` | 3.10–3.11 | |
| 13 | `13-3d-view.md` | 3.12–3.13 | |
| 14 | `14-loads.md` | 4.1 | |
| 15 | `15-load-takedown.md` | 4.2–4.3 | |
| 16 | `16-wind-and-bracing.md` | 4.4–4.5 | |
| 17 | `17-out-of-date-and-jobs.md` | 4.6–4.8 (4.8 = 17b takedown view) | |
| 18 | `18-beams-in-building.md` | 5.1 | |
| 19 | `19-slab-design.md` | 5.2 | |
| 20 | `20-column-design.md` | 5.3 | |
| 21 | `21-wall-design.md` | 5.4 | |
| 22 | `22-foundation-design.md` | 5.5–5.6 | |
| 23 | `23-overrides-and-results-table.md` | 5.7–5.8 | |
| 24 | `24-report-builder.md` | 6.1 | |
| 25 | `25-bar-bending-schedule.md` | 6.2 | |
| 26 | `26-member-drawings.md` | 6.3–6.5 | |
| 27 | `27-hardening-and-release.md` | 7.1–7.5 | ✅ B |

> **Build order change (founder, 2026-11-30):** spec 17 is built before spec 16. In the braced method wind only affects walls and cores, and 17 (with step 17b, the takedown view) makes the analysis visible first.
>
> **Build order change (founder, 2026-12-02):** spec 18 (beams in the building) is built next, also before spec 16: wind only affects walls and cores in the braced method, so beam design needs only the gravity analysis already stored. Order: 17 → 18 → 16 → 19 …
>
> **Build order change (founder, 2026-12-09):** after spec 19: 20 (columns) → 22 (foundations) → 16 (wind) → 21 (walls). In a braced frame columns carry no wind, so columns and pads complete a braced building end to end before wind and walls.

## Rules that apply to every spec
- Engineering numbers come only from the Python engine.
- Every design check emits a `CalcStep` with a clause reference.
- Every engineering function has a verification test with a cited source, within 2%.
- Clause numbers in these specs are guides. **Confirm each one against the code document**. If in doubt, mark it `# VERIFY`.
