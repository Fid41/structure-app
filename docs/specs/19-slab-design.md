# 19 – Slab Design

> Build units: 5.2 · Depends on: 02, 15, 17

## 1. Goal
Design one-way and two-way solid slabs to both codes, with traceable calcs and practical reinforcement (bar size and spacing).

## 2. Design
- **One-way:** design a 1 m strip as a beam (continuous where applicable), using code moment coefficients when the conditions are met (BS 8110 Table 3.12/3.13, # VERIFY) or the beam solver otherwise.
- **Two-way restrained:** BS 8110 Table 3.14 moment coefficients by edge condition (the 9 cases), corner torsion steel (cl. 3.5.3.5). EC2: method per decision D3 (e.g. coefficient tables from Concrete Centre guidance), # VERIFY.
- Edge condition (continuous/discontinuous) is detected from neighbouring panels and editable.
- **Checks:** flexure both directions (top and bottom), shear (usually no links; fail if it can't be avoided), span/depth deflection, minimum steel, maximum spacing, cover.
- **Reinforcement:** bar size + spacing (e.g. Y12 @ 200): Y10–Y16 at practical spacings of 100–300 mm in 25 mm steps (founder, 2026-12-04), within each code's maximum spacing.
- **Suggestions:** increase thickness, change bar or spacing, change type (one-way to two-way where valid).

## 3. Implementation

### Step 1: One-way slabs
```
Create engine/codes/bs8110/slab.py and ec2/slab.py one-way design with CalcSteps.
Verification: 1 published example per code within 2%.
```

### Step 2: Two-way slabs
```
Implement edge-condition detection in engine/design/slab_edges.py, then two-way
coefficient design per code, corner torsion steel. Verification: 2 published
examples per code (different edge cases) within 2%.
```

### Step 3: Integrate
```
Design all slabs in the model; status colours; calc panel on click; suggestions.
Compare 2 fixture slabs to your Excel slab sheet.
```

## 4. Dependencies
- Specs: 02, 15, 17

## 5. Scope limits
- **No flat slabs, ribbed or waffle slabs** (v1.1+)
- No openings design (warn if an opening is drawn, later)
- No FE plate analysis

## 6. Check when done
- [ ] Worked examples match within 2% for both codes
- [ ] Edge conditions are detected correctly and can be overridden
- [ ] Reinforcement is practical (standard spacings)
- [ ] 2 fixture slabs match your Excel sheet
- [ ] progress-tracker.md updated for unit 5.2
