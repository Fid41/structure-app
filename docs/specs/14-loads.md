# 14 – Loads

> Build units: 4.1 · Depends on: 02, 10

## 1. Goal
Users choose which load types apply to their project, assign loads to the model, and the app generates the correct code combinations automatically.

## 2. Design
- **Load types** (user ticks which apply): Dead (self-weight automatic) · Superimposed dead (finishes, partitions, services) · Imposed · Roof imposed · Wind (spec 16)
- **Self-weight:** calculated by the engine from geometry × concrete unit weight (default 24 kN/m³ for BS, 25 kN/m³ for EC2, editable, # VERIFY).
- **Load assignments:**
  - Area loads on slabs (kN/m²), per load type, with a "loads library" of named presets (e.g. "Office floor", "Residential", "Roof")
  - Line loads on beams (kN/m), e.g. wall loads, with a helper: wall height × thickness × unit weight
  - Point loads on beams or columns (kN)
- **Combinations:** generated from the DesignCode (spec 02). Shown read-only in a table with factors, so users see exactly what was used.
- Loads appear on the canvas as optional labels or icons.

## 3. Implementation

### Step 1: Load model and combinations
```
Add load types, load cases, area/line/point load models in engine/loads/.
Self-weight generator. Combination generator delegating to DesignCode.
Tests: combinations match each code's factors; self-weight of a known slab/beam.
```

### Step 2: Loads UI
```
Sidebar → Loads: load type checklist, loads library (create/edit presets),
assign area loads to selected slabs, line/point loads to selected beams/columns.
Wall-load helper. Combinations table (read-only).
```

### Step 3: Loads on canvas
```
Optional load labels on canvas (toggle L). Loads included in save/load.
```

## 4. Dependencies
- Specs: 02, 10

## 5. Scope limits
- No load distribution here (spec 15)
- No wind calculation here (spec 16), only the wind load type toggle
- No seismic, snow or temperature loads in v1

## 6. Check when done
- [ ] Self-weight matches a hand calc
- [ ] Combinations exactly match the code tables for both codes
- [ ] Loads assign, display, save and reload
- [ ] Unticked load types are excluded from combinations
- [ ] progress-tracker.md updated for unit 4.1
