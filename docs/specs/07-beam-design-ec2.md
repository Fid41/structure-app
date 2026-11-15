# 07 – Beam Design to Eurocode 2

> Build units: 2.9 · Depends on: 02, 03, 04, 05, 06 · **Milestone A**

## 1. Goal
Add EC2 beam design alongside BS 8110, proving the swappable code layer works. Switching the code in the Quick Beam form must change the calc and the PDF with **no changes** to the UI or the analysis.

## 2. Design
Checks (EN 1992-1-1 + National Annex parameters configurable; **confirm clauses**):
- **Flexure:** K = M/(b d² fck), K′ (0.167 without redistribution, # VERIFY with αcc), z = d[0.5 + √(0.25 − K/1.134)] ≤ 0.95d, As = M/(fyd z). Flanged sections. Compression steel (cl. 6.1, UK-style simplified rectangular block).
- **Shear:** VRd,c (cl. 6.2.2), and when it is exceeded, the variable strut inclination method with cot θ between 1.0 and 2.5, VRd,max, Asw/s (cl. 6.2.3). Minimum links (cl. 9.2.2).
- **Deflection:** span/effective depth limits (cl. 7.4.2, Expressions 7.16a/b, Table 7.4N), with the 310/σs adjustment.
- **Detailing:** As,min (cl. 9.2.1.1), As,max, bar spacing (cl. 8.2), cover (cl. 4.4.1).
- Load combinations from spec 02 (EN 1990 6.10 by default).
- National Annex values sit in one config object per project. Default: UK NA, flagged # VERIFY for Nigerian practice.

## 3. Implementation

### Step 1: EC2 flexure
```
Create engine/codes/ec2/beam.py implementing the same DesignCode beam methods as
BS 8110 (flexure first) with CalcSteps and clauses. Verification: 2 published
EC2 worked examples (e.g. Concrete Centre "Worked Examples to EC2") within 2%.
```

### Step 2: EC2 shear
```
Add shear (VRd,c, variable strut, VRd,max, links, minimum links).
Verification: 2 published examples within 2%.
```

### Step 3: EC2 deflection and detailing
```
Add span/depth deflection, As,min/max, spacing, cover. Edge-case tests matching
spec 04's list. Reuse bar selection and suggestion engine (they must be code-agnostic).
```

### Step 4: Code switch end to end
```
Add a "Design code" select to the Quick Beam form. Same UI, same calc panel,
same PDF generator. Test: same beam in both codes produces two valid sheets with
correct clause references and no BS terms in the EC2 sheet (search for "fcu").
```

## 4. Dependencies
- Specs: 02–06
- Reference: EN 1992-1-1, EN 1990, Concrete Centre EC2 worked examples, *How to Design Concrete Structures using Eurocode 2*

## 5. Scope limits
- Don't copy BS 8110 code and rename variables. Implement EC2 from its own clauses.
- No moment redistribution
- No torsion

## 6. Check when done
- [ ] EC2 results match two independent sources per case within 2%, sources cited (published example, founder Excel, ProtaStructure, or founder hand check; as spec 04 §6)
- [ ] Switching code needs **zero** UI or analysis code changes
- [ ] The EC2 sheet uses fck/fyd terms and EC2 clauses only
- [ ] ✅ **Milestone A review:** you have read both sheets for the same beam and trust them
- [ ] progress-tracker.md updated for unit 2.9
