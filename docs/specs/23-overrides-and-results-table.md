# 23 – Engineer Overrides and Results Table

> Build units: 5.7–5.8 · Depends on: 18–22

## 1. Goal
Let the engineer keep a reinforcement choice the software says fails, **with a recorded reason and clear marking**. Give a single table to review the status of every element.

## 2. Design
- **Override flow:** in the properties or reinforcement panel, the user edits bars. If the result fails, a modal asks for a **mandatory reason** (min 10 characters). Then:
  - Status becomes `override_fail`
  - Canvas and 3D show red hatching. The calc panel shows a red banner: "✗ FAILS – check again (engineer override)", plus the reason, user and date.
  - The override is stored in the `overrides` table
- Overrides that pass are just normal user choices (no reason needed).
- Removing an override returns the element to the engine's own design.
- **Results table:** columns ID · type · storey · section · reinforcement · governing check · utilisation (bar) · status. Filters: type, storey, status. Sort by utilisation. Export CSV. Synced selection.

## 3. Implementation

### Step 1: Override model and flow (unit 5.7)
```
Add overrides storage and API. Reinforcement editor in properties panel.
Engine re-checks user reinforcement; if fail → require reason; status
override_fail. Tests: cannot save failing override without reason; reason stored
with user and timestamp; removal restores engine design.
```

### Step 2: Visuals
```
Hatch pattern on canvas and 3D for override_fail; red banner in calc panel with
reason.
```

### Step 3: Results table (unit 5.8)
```
Build Results table per spec 23 §2 with filters, sort, CSV export, synced selection.
```

## 4. Dependencies
- Specs: 18, 19, 20, 21, 22

## 5. Scope limits
- No approval workflow or multi-user sign-off
- An override never hides the failing CalcSteps; they still show

## 6. Check when done
- [ ] A failing override can't be saved without a reason
- [ ] The hatching and red banner appear
- [ ] Reason, user and time are stored and shown
- [ ] The results table filters, sorts, exports and syncs selection
- [ ] progress-tracker.md updated for units 5.7–5.8
