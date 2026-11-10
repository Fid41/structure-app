# 12 – Model Validation and Selection Sync

> Build units: 3.10–3.11 · Depends on: 10

## 1. Goal
Stop bad models before analysis. The app **blocks analysis** until the model is valid and shows exactly where each problem is. Selection stays in sync everywhere.

## 2. Design
- **Validation rules** (engine), each with an ID, severity, message and element IDs:
  - Errors (block analysis): beam end not supported by a column, wall or beam · column with nothing below it and no foundation at the lowest level · slab panel not closed · element missing size or material · foundation without a soil profile · overlapping duplicate elements · column stack misaligned between storeys beyond tolerance
  - Warnings (allow analysis): very slender member · tall building with no walls or cores (see spec 16) · unusually large span
- **Error list** (bottom drawer): grouped by severity. Click a row to switch storey, zoom to the element and select it.
- The **Analyse button** is disabled while errors exist, with a tooltip showing the error count.
- Validation runs on demand ("Validate") and automatically before Analyse.
- **Selection sync:** a single `selectedIds` in the UI store, used by the canvas, 3D view, results table and error list.

## 3. Implementation

### Step 1: Validation engine (unit 3.10)
```
Create engine/validation/ with a rule registry; implement rules from spec 12 §2,
each with unit tests (one failing and one passing model per rule).
Endpoint POST /validate returns issues.
```

### Step 2: Error list UI
```
Build the error list drawer per spec 12 §2; clicking zooms and selects.
Disable Analyse while errors exist. Status bar shows the error count.
```

### Step 3: Selection sync (unit 3.11)
```
Move selection to a single Zustand store; canvas, error list (and later results
table and 3D view) read and write it. Tests: selecting in one place highlights in
all others.
```

## 4. Dependencies
- Specs: 10

## 5. Scope limits
- No automatic fixing of errors
- No engineering design checks here (those are design results, not validation)

## 6. Check when done
- [ ] Every rule has a failing-model test
- [ ] Analyse is blocked with errors present and allowed with only warnings
- [ ] Clicking an error zooms to the right element on the right storey
- [ ] Selection syncs across the canvas and the error list
- [ ] progress-tracker.md updated for units 3.10–3.11
