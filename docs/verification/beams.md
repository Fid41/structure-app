# Beam verification: 4-storey building (spec 18 step 3)

> Date: 2026-12-03 · Engine at commit 8975cfd; B3 support B updated for spec 18 step 4 (two layers) · Test: `engine/tests/verification/test_beams_4storey.py`
> (hand calculation in `engine/tests/verification/hand_calc.py`). Re-run and print these tables with
> `python -m verification.test_beams_4storey` from `engine/tests`.

## 1. Result

Three beams, both codes, 46 values per code: **every engine value matches the independent
hand calculation within 0.00001 %** (largest difference 3.1 × 10⁻⁶ % BS 8110, 7.9 × 10⁻⁶ % EC2,
both from numerical integration in the hand calculation). Nothing is over 1 %, so nothing is
flagged (⚑) for the founder. The test fails if any value is more than 2 % off
(code-standards §3).

One design result to note (not a mismatch): under BS 8110, support B of B3 is **doubly
reinforced** and needs more steel than one layer of Y25 holds in the 230 mm web (3Y25 =
1473 mm²). Since spec 18 step 4 the engine uses **two layers, 2Y25 / 2Y20**, with d to their
centroid: ȳ = (981.7 × 52.5 + 628.3 × 100) / 1610.1 = 71.04 mm, d = 378.96 mm, so K = 0.1862,
As′ = 224.4 mm² and As = 1537.0 mm² ≤ 1610.1 mm² (the hand calculation repeats this with
its own centroid; the layer gap is the 25 mm setting).

## 2. What was checked

| Beam | Where | Section |
|---|---|---|
| **B3** internal continuous span | L1, grid y = 4500, line B3+B4 (2 × 6 m), span 1 | T-beam, slabs both sides |
| **B1** edge beam | L1, grid y = 0, line B1+B2 (2 × 6 m), span 1 | L-beam, slab one side |
| **B49** cantilever | L1, 2.0 m past C3 on grid y = 0 (variant, below), line B1+B2+B49, span 3 | rectangular |

For each: design moments (sagging, hogging), end shears, effective flange width, K, z and
As required (span and support), shear (v and vc, or VRd,c), links required and link spacing,
and the deflection check (modification factor or 310/σs and basic l/d, allowable span/d).

## 3. Inputs

The fixture `engine/tests/fixtures/building_4storey.py` (also saved as `building_4storey.mtsd`):

- grid 2 × 6 m (x) by 2 × 4.5 m (y); columns 300 × 300 at every intersection, four 3 m storeys;
- beams 230 × 450 on every grid line; slabs 150 mm two-way in each 6 × 4.5 m bay;
- loads: slab self-weight 0.150 × 24 = 3.6 kN/m², superimposed dead 1.5 kN/m², imposed
  2.5 kN/m² on L1 (the storey checked); concrete 24 kN/m³ in both codes;
- cover 30 mm, links φ10 with 2 legs, largest main bar Y25 (project settings);
- BS 8110: fcu 30, fy 460, fyv 460 N/mm², edition 1997 + Amd 3 (γms 1.15);
- EC2: fck 30, fyk 500, fywk 500 N/mm², UK National Annex, Expr. (6.10).

**Cantilever variant.** The fixture has no cantilever, so the check adds one (in the test,
not in the fixture): B49, 230 × 450, on L1 from C3 (12 000, 0) 2.0 m further along grid
y = 0, with a 10 kN/m superimposed dead and a 5 kN/m imposed line load (a cladding / balcony
edge line). No slab sits on it, so its self-weight is the bare 0.23 × 0.45 × 24 = 2.484 kN/m.

**Taken from the engine** (detailing choices, not checked here): the bars it chose in each
section, which set d (to the centroid of the bars, with the 25 mm layer gap where there are
two layers) and As,prov; d′ of the compression bars at B3's support (BS 8110).

## 4. How the hand calculation works

Written separately from the engine (`hand_calc.py` imports nothing from the engine's
analysis or design):

- **Loads** from the slab geometry: 45° dispersal, so a 6 m side of a 6 × 4.5 m bay takes a
  trapezoid rising to 2.25 m width over 2.25 m at each end; beam self-weight net of the slab
  over it, (b·h − b/2 × hf per side with a slab) × 24: 2.070 kN/m edge, 1.656 kN/m internal.
- **Moments and shears** by the three-moment equation (Clapeyron) for two equal pinned
  spans, the free moments integrated numerically at 1 mm steps, with each code's pattern
  loading: BS 8110 cl. 3.2.1.2.2 (all spans 1.4Gk + 1.6Qk; each span alone, the other 1.0Gk);
  EC2 UK NA (all spans 1.35Gk + 1.5Qk; each span alone, the other 1.35Gk). The cantilever by
  statics: M = wL²/2, V = wL.
- **Sections** from the code formulas typed out again: BS 8110 cl. 3.4.1.5, 3.4.4.4,
  Tables 3.7-3.10; EN 1992-1-1 cl. 5.3.2.1, 6.1, 6.2, Expr. 7.16a and 7.17, 9.1N, 9.5N, the UK NA
  40K cap and the flange factor.

### Worked example: B1, BS 8110, support B (all spans loaded)

- Slab on B1: gk = 3.6 + 1.5 = 5.1 kN/m², qk = 2.5 kN/m²; trapezoid peak (2.25 m wide)
  1.4 × 5.1 × 2.25 + 1.6 × 2.5 × 2.25 = 16.065 + 9.000 = 25.065 kN/m; beam 1.4 × 2.070 =
  2.898 kN/m.
- Fixed-end moment of a symmetric trapezoid (ramps a = 2.25 m on L = 6 m):
  pL²/12 × (1 − 2(a/L)² + (a/L)³) = 25.065 × 36/12 × 0.771484 = 58.012 kN·m; of the beam UDL
  2.898 × 36/12 = 8.694 kN·m; together 66.706 kN·m per span.
- Two equal pinned spans: M_B = −¾ (FEM₁ + FEM₂) = −¾ × 133.41 = **−100.06 kN·m** (engine
  −100.06).
- Shear at B: W = 25.065 × 3.75 + 2.898 × 6 = 111.38 kN; R_A = 111.38/2 − 100.06/6 = 39.01 kN;
  V_B = 111.38 − 39.01 = **72.37 kN** (engine 72.37).
- Section 230 × 450, 3Y20: d = 450 − 30 − 10 − 10 = 400 mm;
  K = 100.06 × 10⁶ / (230 × 400² × 30) = **0.0906** ≤ 0.156;
  z = 400 [0.5 + √(0.25 − 0.0906/0.9)] = **354.6 mm** ≤ 0.95d;
  As = 100.06 × 10⁶ / (460/1.15 × 354.6) = **705.5 mm²** ≤ 3Y20 = 942.5 mm² (engine 705.5).

## 5. Engine against hand calculation

Engine values are the calc trace values (full precision); "Diff." = (engine − hand)/hand.

### BS 8110-1:1997 + Amd 3 (2007)

| Beam | Quantity | Unit | Engine | Hand | Diff. |
|---|---|---|---|---|---|
| B3 | M sagging, span 1 | kN·m | 130.7 | 130.7 | -0.000 % |
| B3 | M hogging, support B | kN·m | 184.5 | 184.5 | -0.000 % |
| B3 | V at A | kN | 78.32 | 78.32 | +0.000 % |
| B3 | V at B (span 1) | kN | 131.7 | 131.7 | -0.000 % |
| B3 | Effective flange width bf | mm | 1070 | 1070 | +0.000 % |
| B3 | K, span 1 | - | 0.02577 | 0.02577 | -0.000 % |
| B3 | z, span 1 | mm | 377.6 | 377.6 | +0.000 % |
| B3 | As req, span 1 | mm² | 865.3 | 865.3 | -0.000 % |
| B3 | d, support B | mm | 379 | 379 | +0.000 % |
| B3 | K, support B | - | 0.1862 | 0.1862 | -0.000 % |
| B3 | z, support B | mm | 294.4 | 294.4 | +0.000 % |
| B3 | As req, support B | mm² | 1537 | 1537 | -0.000 % |
| B3 | v at B | N/mm² | 1.511 | 1.511 | -0.000 % |
| B3 | vc at B | N/mm² | 0.8352 | 0.8352 | +0.000 % |
| B3 | Asv/sv required at B | mm²/mm | 0.3885 | 0.3885 | -0.000 % |
| B3 | Link spacing at B | mm | 275 | 275 | +0.000 % |
| B3 | MF tension steel | - | 1.664 | 1.664 | +0.000 % |
| B3 | Allowable span/d, span 1 | - | 34.6 | 34.6 | +0.000 % |
| B1 | M sagging, span 1 | kN·m | 70.15 | 70.15 | -0.000 % |
| B1 | M hogging, support B | kN·m | 100.1 | 100.1 | -0.000 % |
| B1 | V at A | kN | 43.26 | 43.26 | +0.000 % |
| B1 | V at B (span 1) | kN | 72.37 | 72.37 | -0.000 % |
| B1 | Effective flange width bf | mm | 650 | 650 | +0.000 % |
| B1 | K, span 1 | - | 0.02248 | 0.02248 | -0.000 % |
| B1 | z, span 1 | mm | 380 | 380 | +0.000 % |
| B1 | As req, span 1 | mm² | 461.5 | 461.5 | -0.000 % |
| B1 | d, support B | mm | 400 | 400 | +0.000 % |
| B1 | K, support B | - | 0.09063 | 0.09063 | -0.000 % |
| B1 | z, support B | mm | 354.6 | 354.6 | +0.000 % |
| B1 | As req, support B | mm² | 705.5 | 705.5 | -0.000 % |
| B1 | v at B | N/mm² | 0.7866 | 0.7866 | -0.000 % |
| B1 | vc at B | N/mm² | 0.677 | 0.677 | +0.000 % |
| B1 | Asv/sv required at B | mm²/mm | 0.23 | 0.23 | +0.000 % |
| B1 | Link spacing at B | mm | 300 | 300 | +0.000 % |
| B1 | MF tension steel | - | 1.957 | 1.957 | +0.000 % |
| B1 | Allowable span/d, span 1 | - | 41.49 | 41.49 | +0.000 % |
| B49 (cantilever) | M hogging at the root (C) | kN·m | 50.96 | 50.96 | -0.000 % |
| B49 (cantilever) | V at the root | kN | 50.96 | 50.96 | -0.000 % |
| B49 (cantilever) | K at the root | - | 0.0457 | 0.0457 | -0.000 % |
| B49 (cantilever) | z at the root | mm | 380.4 | 380.4 | +0.000 % |
| B49 (cantilever) | As req at the root | mm² | 334.9 | 334.9 | -0.000 % |
| B49 (cantilever) | v at the root | N/mm² | 0.5511 | 0.5511 | -0.000 % |
| B49 (cantilever) | vc at the root | N/mm² | 0.5088 | 0.5088 | +0.000 % |
| B49 (cantilever) | Link spacing | mm | 300 | 300 | +0.000 % |
| B49 (cantilever) | MF tension steel | - | 1.422 | 1.422 | +0.000 % |
| B49 (cantilever) | Allowable span/d | - | 9.953 | 9.953 | +0.000 % |

### EN 1992-1-1 + UK NA, EN 1990 Expr. (6.10)

| Beam | Quantity | Unit | Engine | Hand | Diff. |
|---|---|---|---|---|---|
| B3 | M sagging, span 1 | kN·m | 117.6 | 117.6 | -0.000 % |
| B3 | M hogging, support B | kN·m | 176.2 | 176.2 | -0.000 % |
| B3 | V at A | kN | 71.95 | 71.95 | +0.000 % |
| B3 | V at B (span 1) | kN | 125.8 | 125.8 | -0.000 % |
| B3 | Effective flange width bf | mm | 2104 | 2104 | +0.000 % |
| B3 | K, span 1 | - | 0.01164 | 0.01164 | -0.000 % |
| B3 | z, span 1 | mm | 380 | 380 | +0.000 % |
| B3 | As req, span 1 | mm² | 711.6 | 711.6 | -0.000 % |
| B3 | d, support B | mm | 397.5 | 397.5 | +0.000 % |
| B3 | K, support B | - | 0.1616 | 0.1616 | -0.000 % |
| B3 | z, support B | mm | 329 | 329 | +0.000 % |
| B3 | As req, support B | mm² | 1232 | 1232 | -0.000 % |
| B3 | VRd,c at B | kN | 68.31 | 68.31 | +0.000 % |
| B3 | Asw/s required at B | mm²/mm | 0.3235 | 0.3235 | -0.000 % |
| B3 | Link spacing at B | mm | 275 | 275 | +0.000 % |
| B3 | Basic l/d | - | 103.3 | 103.3 | +0.000 % |
| B3 | 310/σs factor | - | 1.324 | 1.324 | +0.000 % |
| B3 | Allowable span/d, span 1 | - | 52 | 52 | +0.000 % |
| B1 | M sagging, span 1 | kN·m | 62.97 | 62.97 | -0.000 % |
| B1 | M hogging, support B | kN·m | 95.65 | 95.65 | -0.000 % |
| B1 | V at A | kN | 39.75 | 39.75 | +0.000 % |
| B1 | V at B (span 1) | kN | 69.19 | 69.19 | -0.000 % |
| B1 | Effective flange width bf | mm | 1167 | 1167 | +0.000 % |
| B1 | K, span 1 | - | 0.01113 | 0.01113 | -0.000 % |
| B1 | z, span 1 | mm | 381.9 | 381.9 | +0.000 % |
| B1 | As req, span 1 | mm² | 379.3 | 379.3 | -0.000 % |
| B1 | d, support B | mm | 400 | 400 | +0.000 % |
| B1 | K, support B | - | 0.08664 | 0.08664 | -0.000 % |
| B1 | z, support B | mm | 366.6 | 366.6 | +0.000 % |
| B1 | As req, support B | mm² | 600 | 600 | -0.000 % |
| B1 | VRd,c at B | kN | 51.57 | 51.57 | +0.000 % |
| B1 | Asw/s required at B | mm²/mm | 0.2016 | 0.2016 | +0.000 % |
| B1 | Link spacing at B | mm | 300 | 300 | +0.000 % |
| B1 | Basic l/d | - | 133.1 | 133.1 | +0.000 % |
| B1 | 310/σs factor | - | 1.06 | 1.06 | +0.000 % |
| B1 | Allowable span/d, span 1 | - | 52 | 52 | +0.000 % |
| B49 (cantilever) | M hogging at the root (C) | kN·m | 48.71 | 48.71 | -0.000 % |
| B49 (cantilever) | V at the root | kN | 48.71 | 48.71 | -0.000 % |
| B49 (cantilever) | K at the root | - | 0.04368 | 0.04368 | -0.000 % |
| B49 (cantilever) | z at the root | mm | 381.9 | 381.9 | +0.000 % |
| B49 (cantilever) | As req at the root | mm² | 293.3 | 293.3 | -0.000 % |
| B49 (cantilever) | VRd,c at the root | kN | 44.54 | 44.54 | +0.000 % |
| B49 (cantilever) | Link spacing | mm | 300 | 300 | +0.000 % |
| B49 (cantilever) | Basic l/d | - | 14.41 | 14.41 | +0.000 % |
| B49 (cantilever) | 310/σs factor | - | 1.371 | 1.371 | +0.000 % |
| B49 (cantilever) | Allowable span/d | - | 16 | 16 | +0.000 % |

## 6. Limits of this check

- It checks the engine's arithmetic and its implementation of the methods: load dispersal,
  pattern loading, effective flange width, flexure, shear, deflection and detailing rules.
  It does not check the method choices themselves (45° dispersal for both codes, pattern
  rules, flange width, practice limits); those are the open VERIFY rows in the progress
  tracker.
- The hand calculation was written by Claude, separately from the engine code, not by an
  engineer. 👤 The founder should review section 4 and the worked example, ideally against
  the founder's own Excel sheet (`docs/RC_Design_BS8110.xlsx`) or ProtaStructure for at
  least one beam.
- Bar choices are the engine's (section 3); spacing, cover and minimum steel are checked by the
  engine and its unit tests, not repeated here.
