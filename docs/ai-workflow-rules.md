# AI Workflow Rules

Rules for any AI coding assistant working on this project. Paste or reference this file at the start of every session.

## 1. Before writing code
1. Read `project-overview.md`, `architecture-context.md`, `code-standards.md` and `progress-tracker.md`.
2. Work on **one build unit at a time**, the one named in the prompt. Restate its "done when" condition before starting.
3. If the unit is unclear or conflicts with the docs, **stop and ask**. Do not guess.

## 2. While writing code
- Keep changes inside the unit's scope. No "while I'm here" refactors.
- Follow `code-standards.md` exactly: types, units in names, CalcSteps, tests.
- **No new dependencies** without asking first and explaining why.
- Don't change the folder layout, API contract or data model without approval. If one needs to change, propose the change to `architecture-context.md` first.
- Never put engineering calculations in the UI.

## 3. Engineering safety rules (strict)
- **Never invent a code clause, table value, coefficient or formula.** If you aren't certain, write `# VERIFY: <what to check>` and list it in your summary. A human confirms it against the code document.
- Every formula has a clause reference. Every design function has a verification test with a cited source.
- Never weaken a test to make it pass. If a verification test fails, report it; don't adjust the expected value.
- Never add automatic resizing of members. Suggestions only.
- Treat BS 8110 and EC2 as separate implementations. Don't copy one into the other with renamed variables.

## 4. Finishing a unit
1. Run all tests (`pytest`, `mypy`, `ruff`, `vitest`, `eslint`). Report the results.
2. Confirm the "done when" condition is met, and show how (test names, a screenshot description or the commands run).
3. List any `VERIFY` items and open questions.
4. Update `progress-tracker.md`: unit number, date, status, notes.
5. Suggest a commit message in the format `unit X.Y: <summary>`.

## 5. Prompt template for the founder

```
Context: read /docs/*.md.
Unit: <number and title from build-plan.md>
Done when: <copy condition>
Constraints: only touch <folders>. No new dependencies.
Reference for verification: <book/page or Excel sheet>.
When finished: run tests, update progress-tracker.md, list VERIFY items.
```

## 6. Red flags (stop and ask the human)
- A test can only pass by changing an engineering expected value
- Two code documents seem to disagree
- The unit needs a change to the data model or API
- Size: ~400 production lines is a guide. If one coherent module exceeds it, proceed and mention the size in the report. Ask before starting only if the estimate is over ~800 lines or the change spans unrelated concerns. Tests don't count toward this limit; thorough tests are encouraged.
