# 15 – Load Takedown

> Build units: 4.2–4.3 · Depends on: 03, 14

## 1. Goal
Carry gravity loads through the whole building, slab → beam → column → foundation, transparently enough that an engineer can check it by hand.

## 2. Design
- **Slab → beam:**
  - One-way slabs: load to the two long-side supports, by tributary width
  - Two-way slabs: triangular/trapezoidal distribution (45° yield-line method) to all four edges. For BS 8110, optionally use the Table 3.15 shear coefficients (# VERIFY). The EC2 method is decision D3.
  - The method used is recorded as a CalcStep
- **Beam → support:** each beam line is solved with spec 03 (pattern loading). Reactions go to the supporting column, wall or beam (beam-on-beam supported).
- **Column:** sum reactions storey by storey, top down, plus column self-weight. Imposed load reduction with the number of floors (BS 6399-1 Table 2 / EN 1991-1-1 cl. 6.3.1.2), user can turn it off (# VERIFY).
- **Foundation:** column/wall load at base plus foundation self-weight (spec 22).
- **Order:** the dependency graph (spec 17) gives the solve order: roof down.
- **Output per element:** load sources ("from S3: 45.2 kN/m trapezoidal") so the calc panel can show where every load came from.

## 3. Implementation

### Step 1: Slab distribution (unit 4.2)
```
Create engine/analysis/slab_distribution.py: one-way tributary and two-way 45°
distribution to supporting beams/walls for rectangular and skewed panels, with
CalcSteps. Verify against a hand calc for a 2-bay example.
```

### Step 2: Beam lines and reactions
```
Group collinear connected beams into continuous beam lines; solve each with the
beam solver (spec 03); map reactions to supports (column, wall, or another beam —
solve supported beams first).
```

### Step 3: Column takedown (unit 4.3)
```
Accumulate loads down column stacks with self-weight and optional imposed load
reduction. Record load sources. Verification: a 4-storey test building — compare
every column and foundation load to a hand takedown within 2%.
Save the test building as a fixture: engine/tests/fixtures/building_4storey.
```

## 4. Dependencies
- Specs: 03, 14

## 5. Scope limits
- No frame action. Columns get moments only from the code simplified rules in spec 20.
- No wind here (spec 16)
- No moment redistribution

## 6. Check when done
- [ ] Two-way slab distribution matches a hand calc
- [ ] Beam-on-beam supports are handled in the correct order
- [ ] The 4-storey building matches the hand takedown within 2% at every column and foundation
- [ ] Every element lists where its loads came from
- [ ] progress-tracker.md updated for units 4.2–4.3
