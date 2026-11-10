# 03 – Beam Analysis Engine

> Build units: 2.1–2.2 · Depends on: 02

## 1. Goal
A reliable continuous-beam solver that produces **bending moment and shear force envelopes and support reactions**, including the pattern loading each code requires. Every beam design in the app rests on this.

## 2. Design
- Method: direct stiffness method on a line of beam elements. Supports can be pinned, fixed or free (cantilever end).
- Inputs (N, mm): span lengths, support types, EI per span (constant by default), load cases (UDL full or partial, point loads, trapezoidal/triangular loads from slabs).
- Outputs per load case: moments, shears and deflections at ≥ 21 stations per span, plus reactions.
- **Pattern loading:**
  - BS 8110: the load arrangements from cl. 3.2.1.2.2 (all spans max; alternate spans max/min). Mark # VERIFY on the exact wording.
  - EC2: alternate spans and adjacent spans loaded (EN 1992-1-1 cl. 5.1.3 and its NA)
- **Envelope:** max and min M and V at every station across all arrangements, plus max reactions.
- Pure functions, no I/O. Results are dataclasses.

## 3. Implementation

### Step 1: Stiffness solver (unit 2.1)
```
Create engine/analysis/beam_solver.py. Implement direct stiffness for continuous
beams with pinned/fixed/free supports, UDL, partial UDL, point loads and linearly
varying loads. Return moments, shears, deflections at stations and reactions.
Verification tests (cite source in comments): simply supported UDL, propped
cantilever, fixed-fixed, 2-span and 3-span equal UDL (compare to standard
coefficients, e.g. 2-span support moment = -wL²/8), cantilever point load.
Tolerance 0.5%.
```

### Step 2: Pattern loading and envelopes (unit 2.2)
```
Create engine/analysis/patterns.py. Given dead and imposed load cases and a
DesignCode, generate the code's load arrangements (BS 8110 and EC2 rules from
spec 03 §2; put the rules inside each code module, not here). Run the solver for
each and build envelopes (Mmax, Mmin, Vmax, Vmin per station, Rmax per support).
Verification: a published 3- or 4-span pattern-loading example for each code
within 2%. Cite source.
```

### Step 3: Analysis calc steps
```
Add CalcSteps summarising analysis: load values per arrangement, max span moments,
max support moments, max shears, reactions, with clause for the pattern rule.
These appear at the top of every beam calc sheet.
```

## 4. Dependencies
- Specs: 02
- Libraries: numpy (allowed for matrix solving)

## 5. Scope limits
- No moment redistribution in v1 (note it as an assumption in the CalcSteps)
- No frames and no columns in the stiffness model (method B is v2)
- No design checks (spec 04)

## 6. Check when done
- [ ] Every textbook case matches within 0.5%
- [ ] Pattern loading examples match within 2% for both codes
- [ ] Envelopes include both hogging and sagging
- [ ] Assumptions (no redistribution, constant EI) appear as CalcSteps
- [ ] progress-tracker.md updated for units 2.1–2.2
