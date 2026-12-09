# Slab verification (spec 19 step 3c)

> Date: 2026-12-08 · Test: `engine/tests/verification/test_slabs.py` (hand calculation in
> `engine/tests/verification/slab_hand_calc.py`, cases built in `slabs_cases.py`). Re-run and
> print these tables with `python -m verification.test_slabs` from `engine/tests`.

## 1. Result

Four slab cases in both codes, 51 values per code: **every engine value matches the
independent hand calculation; the largest difference is below 0.000005 %** (float round-off).
Nothing is over 1 %, so nothing is flagged (⚑). The test fails if any value is more than 2 %
off (code-standards §3).

The first run found one real difference, now resolved. Beams used As,req = max(As, As,min) in
the span/depth check while slabs used As from flexure. The BS 8110 edge panel's allowable
span/d differed by 5 % (engine 50.46, hand 48.07 with the beam rule). Founder's decision
(2026-12-08): use the code definition for beams and slabs in both codes. BS 8110-1
Table 3.10 defines As,req as "tension reinforcement required at mid-span to resist the
moment due to design ultimate loads"; EN 1992-1-1 cl. 7.4.2 ρ is the required steel for the
design moment. The definition is printed in the fs / ρ step. See section 6 for what changed.

Design results to note (not mismatches), BS 8110 cantilever case only:

- **Cantilever S2 fails span/depth**: actual 1615 / 145 = 11.14 > allowable 7 × 1.395 = 9.77.
  It was accepted as genuine on 2026-12-06 for the 1.5 m × 175 mm cantilever, and the
  parapet here adds to it. Its fix is offered as a suggestion (thicker slab).
- **Back slab S1 fails span/depth on its own span**: 4000 / 145 = 27.59 > 20 × 1.361 = 27.22.
  The back slab is a single simply supported one-way span, and the cantilever does not
  relieve its span moment (founder rule, conservative).
- **Uplift does not occur**: R = 5.54 kN/m ≥ 0, so the check passes.

EC2 passes everywhere.

## 2. What was checked

| Case | Slab | Checked |
|---|---|---|
| **Corner panel**, Table 3.14 case 4 (two adjacent edges discontinuous) | bay at (3000, 2250) of a 3 × 2 grid | n; Msx and Msy at mid-span; hogging at the continuous long and short edges; dx and dy (two layers); K, z and As (short span and both edges); V at the continuous long edge with vc (BS) or VRd,c (EC2); allowable span/d |
| **Edge panel**, case 3 (one long edge discontinuous) | bay at (9000, 2250) | the same |
| **One-way chain**, unequal loads | three 4 m bays, finishes 1.5 / 3.5 / 1.5 kN/m² | M at supports B and C; sagging M in spans 1 and 2; end shears; As in span 1, span 2 and at support B |
| **Cantilever 1.5 m** with its back slab | cantilever off the edge beam of a 4 m one-way back slab | leff; root moment; As at the root; back-span uplift (root moment, far-support reaction R, top steel length into the back slab); As over the beam in the back slab |

## 3. Inputs

All four cases are built through the engine's own commands (`slabs_cases.py`):

- Every case:
  - one storey;
  - columns at every grid intersection and 230 × 450 beams on every grid line;
  - slabs 175 mm, the new-project materials (BS 8110 fcu 30, fy 460; EC2 fck 30, fyk 500), slab cover 25 mm;
  - concrete 24 kN/m³ in both codes, so the self-weight is 4.20 kN/m².
- **Grid:**
  - bays 6000 (x) × 4500 (y) mm, two-way slabs;
  - finishes 1.5 and imposed 2.5 kN/m², so gk = 5.70 kN/m².
- **Chain:**
  - three bays of 4000 × 10000 mm, one-way across 4 m;
  - finishes 1.5 (middle bay 3.5), imposed 2.5 kN/m².
- **Cantilever:**
  - one-way back slab 4000 × 10000 mm, finishes 1.5, imposed 2.5 kN/m²;
  - cantilever slab 1500 mm clear projection off the back slab's edge beam;
  - cantilever loads: finishes 1.5 and imposed 3.0 kN/m², plus a 3 kN/m parapet (dead) on its free edge.

The engine's **bar choices** are taken as inputs, as in the beam verification. They set d
and As,prov (e.g. "Y10 @ 250" → φ 10, As,prov 314.2 mm²/m), and are read from the section
summaries. Everything else is computed independently: loads, n, coefficients, moments,
shears, d, K, z, As, vc / VRd,c, the deflection factors and the back-span reaction.

## 4. Method of the hand calculation

`slab_hand_calc.py` imports nothing from the engine. Its sources:

- **Loads.** gk = 0.175 × 24 + finishes. n:
  - BS 8110: 1.4 gk + 1.6 qk (Table 2.1);
  - EC2 UK NA, Expr. (6.10) (the project default): 1.35 gk + 1.5 qk.
- **Two-way panels.** BS 8110-1 Tables 3.14 and 3.15 for cases 3 and 4, typed from
  `docs/verification/bs8110-tables.md` (the founder's copy). Linear in ly/lx = 1.333.
  - Moments: M = β n lx², with lx 4.5 m.
  - Shears: V = βv n lx.
  - Layers: short-span bars outer, so dx = h − c − φ/2 and dy = h − c − φx − φ/2.
  - EC2 uses the same tables (UK practice, after BS 8110).
- **One-way chain.**
  - Moments by the three-moment equation for each loading pattern. BS: all spans 1.4G + 1.6Q, plus alternate spans with the others at 1.0G. EC2 UK NA: all spans plus alternate, with 1.35G on every span.
  - The envelope of those patterns.
  - End shears from statics.
- **Flexure.** The beam hand calculation's formulas with b = 1000 mm:
  - BS: K, z = d[0.5 + √(0.25 − K/0.9)] ≤ 0.95d, As = M/(fy/1.15 z);
  - EC2: K, z from the UK NA stress block, As = M/(fyd z).
- **Shear.**
  - BS: vc from Table 3.8, depth factor (400/d)^¼ not less than 0.67 (no links).
  - EC2: VRd,c from Expr. (6.2a/b), k ≤ 2, vmin.
- **Deflection.** Each with As,req = As for the design moment (section 1):
  - BS: Table 3.9 (basic 26 with a continuous long edge, else 20), Table 3.10 MFt with fs = 5/8 fy As,req/As,prov.
  - EC2: Expr. (7.16a/b) with K 1.3, 310/σs ≤ 1.5, and l/d ≤ 40K.
- **Cantilever.**
  - leff: BS projection + b/2 (cl. 3.4.1.4); EC2 ln + min(h/2, t/2).
  - Root moment: M = n leff²/2 + γG P leff for the parapet P.
  - Back span: a 1 m strip, simply supported over L = 4 m at 1.0 gk. R = wL/2 − M/L; top steel length L − 2R/w.

## 5. Worked example: corner panel, BS 8110

- gk = 0.175 × 24 + 1.5 = 5.70 kN/m²; n = 1.4 × 5.70 + 1.6 × 2.5 = **11.98 kN/m²**.
- ly/lx = 6.0/4.5 = 1.333; n lx² = 11.98 × 4.5² = 242.6 kN·m/m.
  - Case 4 coefficients, interpolated in Table 3.14: βsx = 0.0523 at mid-span and −0.0707 at the continuous long edge; βsy = 0.034 and −0.045.
  - **Msx = 12.70**, Msx,edge = **17.14**, **Msy = 8.25**, Msy,edge = **10.92 kN·m/m**.
- dx = 175 − 25 − 10/2 = **145 mm** (Y10 outer); dy = 175 − 25 − 10 − 10/2 = **135 mm**.
- Short span:
  - K = 12.70 × 10⁶ / (1000 × 145² × 30) = **0.0201**;
  - z = 0.95d = **137.8 mm**;
  - As = 12.70 × 10⁶ / (460/1.15 × 137.8) = **230.4 mm²/m**, so Y10 @ 300 (261.8).
- Continuous long edge:
  - As = **311.1 mm²/m** (Y10 @ 250, 314.2);
  - V = 0.5067 × 11.98 × 4.5 = **27.31 kN/m**;
  - vc = 0.79 × (100 × 314.2/(1000 × 145))^⅓ × (400/145)^¼ / 1.25 × (30/25)^⅓ = **0.520 N/mm²**.
- Span/depth:
  - basic 26 (one long edge continuous);
  - fs = 5/8 × 460 × 230.4/261.8 = 253.0;
  - MFt = 0.55 + (477 − 253.0)/(120 × (0.9 + 0.604)) = 1.791;
  - allowable = 26 × 1.791 = **46.57**; actual 4500/145 = 31.0.

Every bold value equals the engine's step to the printed digits (tables below).

Cantilever, BS 8110:

- leff = 1500 + 230/2 = **1615 mm**; n = 1.4 × 5.70 + 1.6 × 3.0 = 12.78 kN/m².
- M = 12.78 × 1.615²/2 + 1.4 × 3.0 × 1.615 = 16.67 + 6.78 = **23.45 kN·m/m**.
- Back span:
  - w = 1.0 × 5.70 = 5.70 kN/m;
  - R = 5.70 × 4/2 − 23.45/4 = 11.40 − 5.86 = **5.54 kN/m** ≥ 0, so no uplift;
  - top steel length 4 − 2 × 5.54/5.70 = **2.06 m**.

## 6. Change made by this verification (As,req in span/depth)

The rule now applies to beams and slabs in both codes.

- **Slabs.** The design already used As from flexure, so no slab result changed.
- **Quick beam fixtures and the Milestone A reference beam** (BS 8110, 6/4/6 m, calc sheet snapshots):
  - Span 2 of the BS reference, where As,min (234) governed: fs 198.28 → 47.29 N/mm². MFt was capped at 2 before and stays 2, so the allowable span/d is unchanged.
  - The EC2 reference's nominal span 2 (As = 0) no longer has a span/depth check: the section has no design moment, as nominal slab sections already did. Its old check passed at 7.2 ≤ 60.0.
  - Steps changed only in text (the definition added to the fs / ρ step) and the steel-for-bar-selection line is gone from the deflection working.
- **Recorded design session:** B2 span 2, fs 198.28 → 62.89. MFt stays at its cap, so the allowable is unchanged.
- **4-storey building, old rule against new** (48 beams, 16 slabs, both codes): **no status and no allowable span/d changed**. Only four EC2 beams changed (B43, B44, B47, B48, where As,min governed): basic l/d 534.7 → 582.3, still capped at 40K.
- **docs/verification/beams.md:** no value changed. Its hand calculation now passes As from flexure, which was larger than As,min at every checked section.
- **One test expectation changed (rule change):** `test_beam_edge_cases.py::test_minimum_steel_governs`, where fs now uses As 97.47 instead of As,min 234.

## 7. Tables

The engine and hand values are printed to 4 significant figures; the difference is computed
on the unrounded values.

### BS 8110

| Case | Quantity | Unit | Engine | Hand | Difference |
|---|---|---|---|---|---|
| Corner panel (case 4) | n | kN/m² | 11.98 | 11.98 | +0.00000 % |
| Corner panel (case 4) | Msx (mid-span) | kN·m/m | 12.7 | 12.7 | +0.00000 % |
| Corner panel (case 4) | Msy (mid-span) | kN·m/m | 8.248 | 8.248 | +0.00000 % |
| Corner panel (case 4) | dx | mm | 145 | 145 | +0.00000 % |
| Corner panel (case 4) | dy | mm | 135 | 135 | +0.00000 % |
| Corner panel (case 4) | K (short span) | - | 0.02013 | 0.02013 | +0.00000 % |
| Corner panel (case 4) | z (short span) | mm | 137.8 | 137.8 | +0.00000 % |
| Corner panel (case 4) | As (short span) | mm²/m | 230.4 | 230.4 | +0.00000 % |
| Corner panel (case 4) | M (long edge, edge_B4) | kN·m/m | 17.14 | 17.14 | +0.00000 % |
| Corner panel (case 4) | d (long edge) | mm | 145 | 145 | +0.00000 % |
| Corner panel (case 4) | As (long edge) | mm²/m | 311.1 | 311.1 | +0.00000 % |
| Corner panel (case 4) | M (short edge, edge_B12) | kN·m/m | 10.92 | 10.92 | +0.00000 % |
| Corner panel (case 4) | d (short edge) | mm | 135 | 135 | +0.00000 % |
| Corner panel (case 4) | As (short edge) | mm²/m | 212.8 | 212.8 | +0.00000 % |
| Corner panel (case 4) | V (long edge, continuous) | kN/m | 27.31 | 27.31 | +0.00000 % |
| Corner panel (case 4) | vc (long edge) | N/mm² | 0.5198 | 0.5198 | +0.00000 % |
| Corner panel (case 4) | allowable span/d | - | 46.57 | 46.57 | +0.00000 % |
| Edge panel (case 3) | n | kN/m² | 11.98 | 11.98 | +0.00000 % |
| Edge panel (case 3) | Msx (mid-span) | kN·m/m | 11.73 | 11.73 | +0.00000 % |
| Edge panel (case 3) | Msy (mid-span) | kN·m/m | 6.793 | 6.793 | +0.00000 % |
| Edge panel (case 3) | dx | mm | 145 | 145 | +0.00000 % |
| Edge panel (case 3) | dy | mm | 135 | 135 | +0.00000 % |
| Edge panel (case 3) | K (short span) | - | 0.01859 | 0.01859 | +0.00000 % |
| Edge panel (case 3) | z (short span) | mm | 137.8 | 137.8 | +0.00000 % |
| Edge panel (case 3) | As (short span) | mm²/m | 212.8 | 212.8 | +0.00000 % |
| Edge panel (case 3) | M (long edge, edge_B5) | kN·m/m | 15.53 | 15.53 | +0.00000 % |
| Edge panel (case 3) | d (long edge) | mm | 145 | 145 | +0.00000 % |
| Edge panel (case 3) | As (long edge) | mm²/m | 281.8 | 281.8 | +0.00000 % |
| Edge panel (case 3) | M (short edge, edge_B12) | kN·m/m | 8.976 | 8.976 | +0.00000 % |
| Edge panel (case 3) | d (short edge) | mm | 135 | 135 | +0.00000 % |
| Edge panel (case 3) | As (short edge) | mm²/m | 175 | 175 | +0.00000 % |
| Edge panel (case 3) | V (long edge, continuous) | kN/m | 25.7 | 25.7 | +0.00000 % |
| Edge panel (case 3) | vc (long edge) | N/mm² | 0.5036 | 0.5036 | +0.00000 % |
| Edge panel (case 3) | allowable span/d | - | 50.46 | 50.46 | +0.00000 % |
| One-way chain | M support B (hogging) | kN·m/m | 21.41 | 21.41 | +0.00000 % |
| One-way chain | M support C (hogging) | kN·m/m | 21.41 | 21.41 | +0.00000 % |
| One-way chain | M span 1 (sagging) | kN·m/m | 16.73 | 16.73 | +0.00000 % |
| One-way chain | M span 2 (sagging) | kN·m/m | 13.18 | 13.18 | +0.00000 % |
| One-way chain | V span 1, left | kN/m | 20.02 | 20.02 | +0.00000 % |
| One-way chain | V span 1, right | kN/m | 29.31 | 29.31 | +0.00000 % |
| One-way chain | V span 2, left | kN/m | 29.56 | 29.56 | +0.00000 % |
| One-way chain | As span1 | mm²/m | 303.7 | 303.7 | +0.00000 % |
| One-way chain | As span2 | mm²/m | 239.1 | 239.1 | +0.00000 % |
| One-way chain | As supportB | mm²/m | 388.5 | 388.5 | +0.00000 % |
| Cantilever 1.5 m | leff | mm | 1615 | 1615 | +0.00000 % |
| Cantilever 1.5 m | M root | kN·m/m | 23.45 | 23.45 | +0.00000 % |
| Cantilever 1.5 m | As root | mm²/m | 425.6 | 425.6 | +0.00000 % |
| Cantilever 1.5 m | M root (back span check) | kN·m/m | 23.45 | 23.45 | +0.00000 % |
| Cantilever 1.5 m | R far support | kN/m | 5.538 | 5.538 | +0.00000 % |
| Cantilever 1.5 m | top steel length into back slab | m | 2.057 | 2.057 | +0.00000 % |
| Cantilever 1.5 m | As back slab over the beam | mm²/m | 425.6 | 425.6 | +0.00000 % |

### EC2 (UK NA)

| Case | Quantity | Unit | Engine | Hand | Difference |
|---|---|---|---|---|---|
| Corner panel (case 4) | n | kN/m² | 11.45 | 11.45 | +0.00000 % |
| Corner panel (case 4) | Msx (mid-span) | kN·m/m | 12.13 | 12.13 | +0.00000 % |
| Corner panel (case 4) | Msy (mid-span) | kN·m/m | 7.88 | 7.88 | +0.00000 % |
| Corner panel (case 4) | dx | mm | 145 | 145 | +0.00000 % |
| Corner panel (case 4) | dy | mm | 135 | 135 | +0.00000 % |
| Corner panel (case 4) | K (short span) | - | 0.01923 | 0.01923 | +0.00000 % |
| Corner panel (case 4) | z (short span) | mm | 137.8 | 137.8 | +0.00000 % |
| Corner panel (case 4) | As (short span) | mm²/m | 202.5 | 202.5 | +0.00000 % |
| Corner panel (case 4) | M (long edge, edge_B4) | kN·m/m | 16.38 | 16.38 | +0.00000 % |
| Corner panel (case 4) | d (long edge) | mm | 145 | 145 | +0.00000 % |
| Corner panel (case 4) | As (long edge) | mm²/m | 273.5 | 273.5 | +0.00000 % |
| Corner panel (case 4) | M (short edge, edge_B12) | kN·m/m | 10.43 | 10.43 | +0.00000 % |
| Corner panel (case 4) | d (short edge) | mm | 135 | 135 | +0.00000 % |
| Corner panel (case 4) | As (short edge) | mm²/m | 187 | 187 | +0.00000 % |
| Corner panel (case 4) | V (long edge, continuous) | kN/m | 26.09 | 26.09 | +0.00000 % |
| Corner panel (case 4) | VRd,c (long edge) | kN/m | 78.62 | 78.62 | +0.00000 % |
| Corner panel (case 4) | allowable span/d | - | 52 | 52 | +0.00000 % |
| Edge panel (case 3) | n | kN/m² | 11.45 | 11.45 | +0.00000 % |
| Edge panel (case 3) | Msx (mid-span) | kN·m/m | 11.2 | 11.2 | +0.00000 % |
| Edge panel (case 3) | Msy (mid-span) | kN·m/m | 6.489 | 6.489 | +0.00000 % |
| Edge panel (case 3) | dx | mm | 145 | 145 | +0.00000 % |
| Edge panel (case 3) | dy | mm | 135 | 135 | +0.00000 % |
| Edge panel (case 3) | K (short span) | - | 0.01776 | 0.01776 | +0.00000 % |
| Edge panel (case 3) | z (short span) | mm | 137.8 | 137.8 | +0.00000 % |
| Edge panel (case 3) | As (short span) | mm²/m | 187 | 187 | +0.00000 % |
| Edge panel (case 3) | M (long edge, edge_B5) | kN·m/m | 14.83 | 14.83 | +0.00000 % |
| Edge panel (case 3) | d (long edge) | mm | 145 | 145 | +0.00000 % |
| Edge panel (case 3) | As (long edge) | mm²/m | 247.7 | 247.7 | +0.00000 % |
| Edge panel (case 3) | M (short edge, edge_B12) | kN·m/m | 8.575 | 8.575 | +0.00000 % |
| Edge panel (case 3) | d (short edge) | mm | 135 | 135 | +0.00000 % |
| Edge panel (case 3) | As (short edge) | mm²/m | 153.8 | 153.8 | +0.00000 % |
| Edge panel (case 3) | V (long edge, continuous) | kN/m | 24.55 | 24.55 | +0.00000 % |
| Edge panel (case 3) | VRd,c (long edge) | kN/m | 78.62 | 78.62 | +0.00000 % |
| Edge panel (case 3) | allowable span/d | - | 52 | 52 | +0.00000 % |
| One-way chain | M support B (hogging) | kN·m/m | 20.47 | 20.47 | +0.00000 % |
| One-way chain | M support C (hogging) | kN·m/m | 20.47 | 20.47 | +0.00000 % |
| One-way chain | M span 1 (sagging) | kN·m/m | 14.99 | 14.99 | +0.00000 % |
| One-way chain | M span 2 (sagging) | kN·m/m | 10.82 | 10.82 | +0.00000 % |
| One-way chain | V span 1, left | kN/m | 18.52 | 18.52 | +0.00000 % |
| One-way chain | V span 1, right | kN/m | 28.01 | 28.01 | +0.00000 % |
| One-way chain | V span 2, left | kN/m | 28.29 | 28.29 | +0.00000 % |
| One-way chain | As span1 | mm²/m | 250.2 | 250.2 | +0.00000 % |
| One-way chain | As span2 | mm²/m | 180.6 | 180.6 | +0.00000 % |
| One-way chain | As supportB | mm²/m | 341.8 | 341.8 | +0.00000 % |
| Cantilever 1.5 m | leff | mm | 1588 | 1588 | +0.00000 % |
| Cantilever 1.5 m | M root | kN·m/m | 21.8 | 21.8 | +0.00000 % |
| Cantilever 1.5 m | As root | mm²/m | 363.9 | 363.9 | +0.00000 % |
| Cantilever 1.5 m | M root (back span check) | kN·m/m | 21.8 | 21.8 | +0.00000 % |
| Cantilever 1.5 m | R far support | kN/m | 5.951 | 5.951 | +0.00000 % |
| Cantilever 1.5 m | top steel length into back slab | m | 1.912 | 1.912 | +0.00000 % |
| Cantilever 1.5 m | As back slab over the beam | mm²/m | 363.9 | 363.9 | +0.00000 % |

## 8. Second source: the founder's Excel sheet (BS 8110)

Sheet "Slab Design" of `docs/verification/RC_Design_BS8110.xlsx` (the founder's own sheet; the file is never edited: values are read from a copy). The sheet uses 0.95 fy, so the engine runs with the "1997 original" edition. Bar choices are not compared: the sheet fixes T12 / T10 and widens the spacing up to 3d; the engine chooses bars at 100-300 mm. The engine is given Y12 bars (`bar_sizes_mm = (12,)`) so its d matches the sheet's where it can. Tests: `tests/codes/bs8110/test_slab_two_way.py::test_founder_excel_two_way_panel`, `tests/codes/bs8110/test_slab.py::test_founder_excel_one_way_slab` (2 %).

**Case 1, the sheet as saved**: two-way restrained, case 4 (corner), lx 4, ly 5 m, h 150, c 25, fcu 25, fy 460, gk 1.5 + self-weight 3.6, qk 2.0 kN/m², n 10.34 kN/m².

| Value | Cell | Sheet | Engine | Difference | Cause |
|---|---|---|---|---|---|
| Msx | E43 | 8.107 | 8.107 | 0 | |
| Msx− | E44 | 10.919 | 10.919 | 0 | |
| Msy | E45 | 5.625 | 5.625 | 0 | |
| Msy− | E46 | 7.445 | 7.445 | 0 | |
| V | E48 | 20.060 | 20.060 | 0 | |
| K short span | E54 | 0.02290 | 0.02290 | 0 | d 119 both |
| As short span | E56 | 164.1 | 163.7 | −0.25 % | fy/1.05 vs 0.95 fy |
| K long span | E65 | 0.01929 | 0.01965 | +1.88 % | d 107 (one bar size per panel, Y12 inner) vs 108 (T10 inner) |
| As long span | E67 | 125.5 | 126.3 | +0.68 % | d 107 vs 108, and fy/1.05 |
| K top | E76 | 0.03084 | 0.03084 | 0 | d 119 both |
| As top | E78 | 221.0 | 220.5 | −0.25 % | fy/1.05 vs 0.95 fy |
| vc | E88 | 0.554 | 0.583 | +5.3 % | steel provided: sheet T12 @ 350 (323 mm²/m), engine Y12 @ 300 (377 mm²/m); (377/323)^⅓ = 1.053, so the formula agrees exactly |

**Case 2, one-way continuous**: on a copy, E9 = "One-way continuous" (type 2) and E12 (ly) = 8 m so the bay is 32 m² > 30 m² (the sheet uses ly only for its bar schedule); recalculated in Excel (LibreOffice is not installed). The engine designs three 4 m spans by Table 3.12; the sheet's 0.086 n lx² and 0.6 n lx are the end span, the first interior support and its shear.

| Value | Cell | Sheet | Engine | Difference | Cause |
|---|---|---|---|---|---|
| n | E28 | 10.34 | 10.34 | 0 | |
| M span | E43 | 14.228 | 14.228 | 0 | |
| M support | E44 | 14.228 | 14.228 | 0 | |
| V | E48 | 24.816 | 24.816 | 0 | |
| K span and support | E54, E76 | 0.04019 | 0.04019 | 0 | d 119 both |
| As span and support | E56, E78 | 288.0 | 287.3 | −0.25 % | fy/1.05 vs 0.95 fy |
| vc | E88 | 0.554 | 0.583 | +5.3 % | steel provided, as Case 1 |

Only vc differs by more than 2 %, and only through the steel provided (a bar choice). Not compared: the sheet's span/depth (E92-E95: fs uses max(As, As,min) and its own As,prov; in Case 1 MF caps at 2 either way, in Case 2 the sheet gives 1.44 at T12 @ 350 and the engine 1.62 at Y12 @ 300 with As from flexure, section 6).
