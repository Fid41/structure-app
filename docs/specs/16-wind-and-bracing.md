# 16 – Wind Loads and Bracing

> Build units: 4.4–4.5 · Depends on: 14, 15

## 1. Goal
Calculate wind loads to the relevant code and send them to the shear walls and cores. Make the **braced-structure assumption** explicit and safe.

## 2. Design
- **Wind standard follows the design code:** BS 8110 projects use BS 6399-2; EC2 projects use EN 1991-1-4.
- **User inputs:** basic wind speed (Nigerian map value entered by the user; # VERIFY source), site altitude, terrain/category, distance to sea, building orientation and two orthogonal directions.
- **Engine calculates:** design wind speed/peak pressure by height, pressure coefficients (simplified building method), and storey shear forces in both directions. All as CalcSteps.
- **Distribution:** storey forces go to walls/cores in proportion to their stiffness (I about the relevant axis). Torsion from eccentricity is calculated and added in a simplified way (# VERIFY approach), and flagged as an assumption.
- **Bracing warning:** if the building has more than N storeys (default 3, configurable) and no walls or cores in a direction, show a blocking-style warning: "Wind cannot be resisted: structure is assumed braced but no walls/cores exist in direction X". The user can proceed only by acknowledging it, and the acknowledgement is printed.
- Assumptions printed on every column and wall calc sheet: "Structure braced; lateral loads resisted by walls/cores only."
- Notional horizontal loads / imperfections: follow each code (decision D6).

## 3. Implementation

### Step 1: Wind parameters UI
```
Loads → Wind: inputs per spec 16 §2, two directions, help text per field.
Saved with project.
```

### Step 2: Wind calculation (unit 4.4)
```
Create engine/loads/wind/bs6399.py and en1991_1_4.py implementing the simplified
methods with CalcSteps. Verification: one published worked example each within 2%.
```

### Step 3: Distribution to walls/cores
```
Compute wall/core stiffness per direction, distribute storey shears, add
simplified torsion. Output per wall: shear and moment per storey. Tests with a
symmetric and an asymmetric core layout.
```

### Step 4: Bracing warning (unit 4.5)
```
Add validation warning per spec 16 §2 with required acknowledgement; store
acknowledgement in project; print it on calc sheets.
```

## 4. Dependencies
- Specs: 14, 15

## 5. Scope limits
- **No sway frames** and no wind on columns (v2)
- No dynamic wind analysis
- No seismic

## 6. Check when done
- [ ] Wind worked examples match within 2% for both standards
- [ ] Storey shears are distributed correctly for symmetric and asymmetric cores
- [ ] The warning appears for tall buildings without walls/cores and the acknowledgement is printed
- [ ] The braced assumption appears on column and wall sheets
- [ ] progress-tracker.md updated for units 4.4–4.5
