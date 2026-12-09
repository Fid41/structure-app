# 20 – Column Design (Braced)

> Build units: 5.3 · Depends on: 15, 17 (built before 16 by founder decision, 2026-12-09: braced columns carry no wind)

## 1. Goal
Design braced RC columns to both codes for axial load with uniaxial or biaxial bending, including slenderness and detailing.

## 2. Design
- **Axial load** from spec 15. **Moments** from the code simplified methods for braced frames: BS 8110 cl. 3.8.2.3 (sub-frame/simplified moments from beams) and EC2 minimum eccentricity/first-order moments (cl. 6.1(4), 5.8). # VERIFY each.
- **Effective length:** end conditions from connected beams (BS 8110 Table 3.19; EC2 cl. 5.8.3.2). Editable.
- **Slenderness:** short vs slender classification; additional moments for slender braced columns (BS 8110 cl. 3.8.3; EC2 nominal curvature cl. 5.8.8).
- **Section design:** a rectangular-section interaction (strain compatibility) used for both codes with code-specific stress blocks and factors. Biaxial bending: BS 8110 cl. 3.8.4.5 enhanced moment method; EC2 cl. 5.8.9 (Expression 5.39).
- **Detailing:** min/max longitudinal steel, minimum bar count and size, links (size and spacing), cover.
- **Output:** bar arrangement (e.g. 8Y20, links Y10 @ 200), utilisation. Column stacks show per-storey results.

## 3. Implementation

### Step 1: Interaction engine
```
Create engine/design/section_interaction.py: strain-compatibility N–M for
rectangular sections with arbitrary bar layout, parametrised by code stress block.
Verify against published N–M chart points within 2%.
```

### Step 2: BS 8110 column
```
codes/bs8110/column.py: effective length, slenderness, additional moments,
simplified moments, biaxial method, detailing, CalcSteps.
Verification: 2 published examples (short and slender) within 2%.
```

### Step 3: EC2 column
```
codes/ec2/column.py: same scope using EC2 clauses. 2 published examples within 2%.
```

### Step 4: Integrate
```
Design all columns in the model per storey; calc panel; suggestions (bigger
section, more/larger bars, higher grade).
```

## 4. Dependencies
- Specs: 15, 17 (16 not needed: no wind on braced columns)

## 5. Scope limits
- **Braced columns only.** Sway columns are v2.
- Rectangular and square only (circular in v1.1)
- No wind moments on columns (braced assumption)

## 6. Check when done
- [ ] Interaction points match published charts within 2%
- [ ] Short and slender examples match for both codes
- [ ] The braced assumption is printed
- [ ] Biaxial cases are tested
- [ ] progress-tracker.md updated for unit 5.3
