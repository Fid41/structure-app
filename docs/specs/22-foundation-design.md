# 22 – Foundation Design (Pad, Strip, Combined)

> Build units: 5.5–5.6 · Depends on: 15, 17, 20, 21

## 1. Goal
Size and design pad, strip and combined footings from the column and wall loads and the soil profile, with full calcs.

## 2. Design
- **Inputs:** support loads (SLS for sizing, ULS for design), soil profile (allowable bearing pressure or parameters), founding depth, concrete and steel, cover (larger for earth contact).
- **Sizing (SLS):** plan area so the bearing pressure is within the allowable, including foundation self-weight and backfill. Eccentric/moment loads give trapezoidal pressure, and no tension is allowed (or flagged).
- **Design (ULS):**
  - Bending at column face → reinforcement both ways
  - Shear at the code critical section (BS 8110: 1.0d; EC2: per cl. 6.2 / 6.4 basic control perimeter at 2d)
  - Punching shear (BS 8110 cl. 3.7.7; EC2 cl. 6.4) and the column-face maximum shear check
  - Minimum steel, spacing, cover
- **Combined footings:** two columns, rectangular (or trapezoidal later). Longitudinal bending/shear diagram from the soil pressure, and transverse design under each column.
- **Strip footings:** under walls, per metre run.
- **EC7:** v1 uses an allowable bearing pressure for both codes. The full EC7 design approach is a later feature (note the assumption).
- **Suggestions:** increase plan size, depth, bar size or spacing.

## 3. Implementation

### Step 1: Pad footings (unit 5.5)
```
codes/bs8110/pad.py and ec2/pad.py: sizing, bending, beam shear, punching,
detailing, CalcSteps. Verification: 1 published example per code within 2%,
plus 1 from your Excel/hotel project if available.
```

### Step 2: Strip and combined (unit 5.6)
```
Strip (per metre) and combined (two columns, rectangular) for both codes.
Verification: 1 published combined footing example within 2%.
```

### Step 3: Integrate
```
Design all foundations in the model using linked soil profiles; calc panel;
status; suggestions. Show footprints sized in 2D and 3D after design.
```

## 4. Dependencies
- Specs: 15, 17, 20, 21

## 5. Scope limits
- **No rafts or piles** (v1.1+)
- No settlement calculation (later; could reuse your geotechnical software)
- No full EC7 partial factor approach in v1

## 6. Check when done
- [ ] Pad and combined examples match within 2% for both codes
- [ ] Eccentric loading is handled and no-tension is checked
- [ ] Every foundation shows its soil profile in its calc
- [ ] The allowable-pressure assumption is printed
- [ ] progress-tracker.md updated for units 5.5–5.6
