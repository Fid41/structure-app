# 04 – Beam Design to BS 8110

> Build units: 2.3–2.6 · Depends on: 02, 03

## 1. Goal
Design reinforced concrete beams to BS 8110-1:1997 for flexure, shear, deflection and detailing. Every step is traceable and every failure comes with a suggested fix.

## 2. Design
- Input: section (rectangular or flanged T/L), fcu, fy, fyv, cover, link size, envelope from spec 03.
- Checks per span and support (clauses are guides; **confirm each one against the code**):
  - **Flexure:** K = M/(b d² fcu), K′ = 0.156 (no redistribution), z = d[0.5 + √(0.25 − K/0.9)] ≤ 0.95d, As = M/((fy/γms) z) (γms from the edition setting: 0.95fy original, 0.87fy Amd 3), compression steel when K > K′ (cl. 3.4.4.4). Flanged beams: neutral axis in or below the flange (cl. 3.4.4.5).
  - **Shear:** v = V/(b d) ≤ min(0.8√fcu, 5 MPa); vc from Table 3.8; links from Table 3.7. Spacing ≤ 0.75d (cl. 3.4.5).
  - **Deflection:** basic span/depth (Table 3.9), tension modification factor (Table 3.10), compression modification factor (Table 3.11), and the 10 m span adjustment (cl. 3.4.6).
  - **Detailing:** min/max steel (Table 3.25, cl. 3.12.6.1), bar spacing (cl. 3.12.11), and cover from exposure and durability.
- **Bar selection:** choose a practical bar arrangement (Y10–Y40, 2 to n bars, fits within the width given cover and spacing). Prefer fewer sizes.
- **Suggestions:** for each failing check, propose the smallest change that passes. Order: bar size or number, then depth, then width, then concrete grade. The engine verifies that each suggestion passes, but never applies it.

## 3. Implementation

### Step 1: Flexure (unit 2.3)
```
Create engine/codes/bs8110/beam.py with flexure design for rectangular and
flanged sections, singly and doubly reinforced, emitting CalcSteps (group "flexure")
for every quantity in spec 04 §2. Verification: 3 published BS 8110 worked
examples (e.g. Mosley & Bungey) within 2% — cite book/edition/page.
```

### Step 2: Shear (unit 2.4)
```
Add shear design per spec 04 §2: v, vmax check, vc (Table 3.8 with fcu and
depth factors), link area and spacing, nominal links where applicable.
CalcSteps group "shear". Verification: 2 published examples within 2%.
```

### Step 3: Deflection and detailing (unit 2.5)
```
Add span/depth deflection check with modification factors and detailing checks
(min/max steel, spacing, cover). Add bar selection that returns a practical
arrangement. CalcSteps groups "deflection" and "detailing".
Edge-case tests: min steel governs, max steel exceeded, K > K', v > vmax,
deflection fail, very short span, cantilever.
```

### Step 4: Suggested fixes (unit 2.6)
```
Create engine/design/suggestions.py: for each failing check produce Suggestion(s)
per the order in spec 04 §2. For each suggestion, re-run the design on a copy and
keep it only if it passes. Never modify the input model. Tests: every failing
edge case returns ≥1 verified suggestion.
```

## 4. Dependencies
- Specs: 02, 03
- Reference: BS 8110-1:1997; Mosley, Bungey & Hulse, *Reinforced Concrete Design*; your checked Excel beam sheet

## 5. Scope limits
- No moment redistribution
- No torsion (v1.1+)
- No EC2 here (spec 07)
- No UI (spec 05)

## 6. Check when done
- [ ] Each flexure and shear case is verified against two independent sources (published example, founder's Excel sheet, ProtaStructure, or BS 8110-3 charts), within 2%, with sources cited
- [ ] All edge cases are tested
- [ ] Every check emits a CalcStep with a clause
- [ ] Every failure has at least one suggestion that passes when re-checked
- [ ] Results match your own Excel sheet for 2 of your past beams
- [ ] progress-tracker.md updated for units 2.3–2.6
