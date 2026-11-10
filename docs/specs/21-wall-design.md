# 21 – Shear Wall and Core Design

> Build units: 5.4 · Depends on: 16, 17, 20

## 1. Goal
Design shear walls and cores as vertical cantilevers resisting wind plus gravity, so the braced assumption is backed by real calcs.

## 2. Design
- **Loads per storey:** axial from gravity (spec 15), shear and moment from wind (spec 16).
- **Wall segments:** each straight wall is designed as a section. Cores are designed as an assembly of connected segments in a simplified way (each leg checked under its share; # VERIFY). Flag this as an assumption.
- **Checks per storey level:** axial + in-plane bending using the section interaction (spec 20) over the wall length, in-plane shear, minimum/maximum vertical and horizontal steel, slenderness (braced/plain wall rules where applicable), cover.
- **Output:** vertical bars (e.g. Y12 @ 200 EF), horizontal bars, utilisation per storey.

## 3. Implementation

### Step 1: Wall section design
```
codes/bs8110/wall.py and ec2/wall.py: reuse section_interaction for in-plane
N–M, add shear and detailing rules with CalcSteps. One published example per code.
```

### Step 2: Cores
```
engine/design/core_designer.py: split cores into legs, distribute loads by
stiffness, design each leg; assumption CalcStep. Test with a C-shaped core.
```

### Step 3: Integrate
```
Design walls/cores per storey; calc panel; status colours; suggestions.
```

## 4. Dependencies
- Specs: 16, 17, 20

## 5. Scope limits
- No coupling beams or link beams
- No out-of-plane bending except a minimum eccentricity
- No seismic detailing

## 6. Check when done
- [ ] Worked examples match within 2%
- [ ] The core simplification is printed as an assumption
- [ ] Every wall in the fixture designs in both codes
- [ ] progress-tracker.md updated for unit 5.4
