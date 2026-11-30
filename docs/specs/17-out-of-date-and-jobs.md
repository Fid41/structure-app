# 17 – Out-of-Date Tracking and Analysis Jobs

> Build units: 4.6–4.8 · Depends on: 15 (built before 16, founder 2026-11-30: spec 16 later adds wind inputs to the wall nodes of the graph)

## 1. Goal
When anything changes, the app marks exactly the affected results as **out of date** and never redesigns silently. Analysis and design run as background jobs with progress and cancel.

## 2. Design
- **Dependency graph (DAG):** slab → supporting beams → supported beams → columns (stack) → foundations. Walls depend on wind inputs and the gravity loads they carry. Project settings (code, materials) are upstream of everything.
- **Input hash:** each result stores a hash of the element's own inputs plus its upstream result hashes. On change, recompute hashes and mark mismatches `out_of_date`.
- Status bar: "⟳ 14 out of date". Canvas and 3D show the amber status.
- **Buttons:** Analyse & Design (all) · Re-run out of date (only stale elements, in dependency order) · Design selected.
- **Jobs:** the engine runs jobs in a worker thread or process. The UI polls `GET /jobs/{id}` for progress ("Designing beams 34/120"). Cancel is supported. Partial results stay valid for completed elements.
- Changing the design code marks everything out of date (with the warning from spec 08).

## 3. Implementation

### Step 1: Dependency graph and hashing (unit 4.6)
```
Create engine/model/dependencies.py: build the DAG from the model; compute input
hashes; mark out_of_date. Tests on the 4-storey fixture: change one slab load →
exactly its beams, their columns below, and foundations become stale; nothing
else.
```

### Step 2: Job runner (unit 4.7)
```
Create engine/jobs/: job queue, progress reporting, cancellation, error capture
per element (one element failing to compute must not stop the job — record an
error status). Endpoints: POST /jobs/analyse, POST /jobs/rerun-stale,
GET /jobs/{id}, POST /jobs/{id}/cancel.
```

### Step 3: UI
```
Top bar buttons, progress toast with cancel, status bar counts, amber status on
canvas and 3D. Re-run processes in dependency order.
```

### Step 4 (17b): Takedown view (unit 4.8)
```
After an analyse job, show the selected column's or wall's takedown trace (spec 15
CalcSteps from the engine, grouped by storey) in the Calculations panel, and a
Column loads table: one row per column/wall base with Gk, Qk, Qk,reduced and the ULS
total for each code combination (value and the combination's working text, both made
by the engine; EC2 uses Qk,reduced only where imposed leads). Synced selection, CSV
export. Nothing computed in the UI.
```

## 4. Dependencies
- Specs: 15, 16

## 5. Scope limits
- **No automatic re-running**, ever
- No distributed or cloud jobs

## 6. Check when done
- [ ] Changing one input marks exactly the right elements stale (tested)
- [ ] Re-run only redesigns stale elements, in order
- [ ] Cancel works and keeps completed results
- [ ] Changing the design code marks everything stale
- [ ] The selected column/wall shows its takedown trace in the Calculations panel, and the Column loads table matches the engine's base reactions and ULS totals (CSV export) (17b)
- [ ] progress-tracker.md updated for units 4.6–4.8
