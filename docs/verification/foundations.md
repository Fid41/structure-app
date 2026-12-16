# Foundation verification (spec 22 step 2e)

> Date: 2026-12-16 · Tests: `engine/tests/verification/test_foundation_sheets.py` (engine
> against the founder's workbooks) and `test_foundations.py` (engine against the independent
> hand calculation in `foundation_hand_calc.py`). Cases are built in `foundation_cases.py`.
> Print the tables with `python -m verification.test_foundation_sheets` and
> `python -m verification.test_foundations` from `engine/tests`.

## 1. Result

**No engine fault was found.**

- **Founder's workbooks (second source).** Seven sheet cases (BS 8110 pad, strip, combined;
  EC2 pad, strip, combined, strap), 67 values compared. 54 agree within 2 % and most agree
  exactly. The other 13 differ by more than 2 %. Each is classified in section 3, and a test
  proves its cause by running the engine with the sheet's assumption, which gives the sheet's
  value.
- **Independent hand calculation.** Strip, combined and strap footings in both codes, 64
  values. Every value matches. The largest difference is 0.24 % (one band As, EC2); every
  other value matches to float round-off.
- **Published examples.** The published combined-footing example and the BS 8110 pad example
  are still pending: no book and page has been given. Their tests are not written yet.

The sheets were read from copies with the Python standard library; the founder's files are
unchanged. The BS 8110 sheets use 0.95 fy, so they are compared under the "1997 original"
edition (γms 1.05). The remaining 0.25 % on every BS As is fy/1.05 against 0.95 fy. The EC2
sheets use Expr. (6.10) 1.35 / 1.5, 0.87 fyk and the UK NA lever arm (K/1.134), which is the
engine's default annex. Each case is given the sheet's plan size and thickness, so the
structural values are compared on the same footing.

## 2. Engine against the workbooks

Cause codes are explained in section 3. A blank cause means the values agree within 2 %.

| Case | Quantity | Cell | Sheet | Engine | Diff. | Cause |
|---|---|---|---|---|---|---|
| BS 8110 pad (Pad Footing) | q,max (Gk + Qk) (kN/m²) | D43 | 174.9 | 178.9 | +2.29 % | M_SLS |
| BS 8110 pad (Pad Footing) | q,min (Gk + Qk) (kN/m²) | D44 | 157.2 | 153.2 | -2.55 % | M_SLS |
| BS 8110 pad (Pad Footing) | M, bars along L (kN·m) | D61 | 558.4 | 558.4 | +0.00 % |  |
| BS 8110 pad (Pad Footing) | As, bars along L (mm²) | D64 | 2482 | 2475 | -0.25 % |  |
| BS 8110 pad (Pad Footing) | As,min (mm²) | D65 | 2340 | 2340 | +0.00 % |  |
| BS 8110 pad (Pad Footing) | M, bars along B (kN·m) | D78 | 535.2 | 535.2 | -0.00 % |  |
| BS 8110 pad (Pad Footing) | As, bars along B (mm²) | D81 | 2451 | 2445 | -0.25 % |  |
| BS 8110 pad (Pad Footing) | V at d, along L (kN) | D95 | 502 | 502 | -0.00 % |  |
| BS 8110 pad (Pad Footing) | V at d, along B (kN) | D100 | 490.2 | 490.2 | +0.00 % |  |
| BS 8110 pad (Pad Footing) | v at the column face (N/mm²) | D107 | 2.224 | 2.478 | +11.45 % | FACE |
| BS 8110 pad (Pad Footing) | Punching Veff at 1.5d (kN) | D112 | 1097 | 1097 | +0.00 % |  |
| BS 8110 pad (Pad Footing) | Punching v at 1.5d (N/mm²) | D113 | 0.2566 | 0.2566 | +0.00 % |  |
| BS 8110 strip (Strip Footing) | q (Gk + Qk) (kN/m²) | D35 | 193.3 | 195.4 | +1.07 % |  |
| BS 8110 strip (Strip Footing) | M at the wall face (kN·m/m) | D46 | 29.99 | 29.99 | -0.00 % |  |
| BS 8110 strip (Strip Footing) | d (mm) | D47 | 344 | 344 | +0.00 % |  |
| BS 8110 strip (Strip Footing) | As (mm²/m) | D52 | 210 | 209.5 | -0.25 % |  |
| BS 8110 strip (Strip Footing) | As,min (mm²/m) | D53 | 520 | 520 | +0.00 % |  |
| BS 8110 strip (Strip Footing) | V at d (kN/m) | D63 | 35.95 | 35.95 | +0.00 % |  |
| BS 8110 strip (Strip Footing) | vc (N/mm²) | D66 | 0.382 | 0.382 | -0.00 % |  |
| BS 8110 strip (Strip Footing) | Distribution steel (mm²) | D69 | 624 | 624 | -0.00 % |  |
| BS 8110 combined (Combined Footing) | q at the left end (kN/m²) | D47 | 198 | 198 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | q at the right end (kN/m²) | D48 | 194.3 | 194.3 | -0.00 % |  |
| BS 8110 combined (Combined Footing) | Hogging M (kN·m) | D65 | 985 | 985 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | As, top (mm²) | D74 | 2824 | 2817 | -0.25 % |  |
| BS 8110 combined (Combined Footing) | As,min, longitudinal (mm²) | D75 | 3042 | 3042 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | Sagging M (kN·m) | D66 | 549 | 375.3 | -31.63 % | SAG_CENTRE |
| BS 8110 combined (Combined Footing) | As, bottom (mm²) | D87 | 1571 | 1074 | -31.64 % | SAG |
| BS 8110 combined (Combined Footing) | V at d, inner faces (kN) | D103 | 720.3 | 720.3 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | V at d, outer faces (kN) | D107 | 152.5 | 152.5 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | v at C1's face (N/mm²) | D115 | 1.199 | 1.205 | +0.48 % |  |
| BS 8110 combined (Combined Footing) | v at C2's face (N/mm²) | D118 | 1.505 | 1.513 | +0.48 % |  |
| BS 8110 combined (Combined Footing) | Transverse M, C1 (kN·m) | D124 | 372.3 | 372.3 | -0.00 % |  |
| BS 8110 combined (Combined Footing) | As, C1 band (mm²) | D128 | 1086 | 1091 | +0.48 % |  |
| BS 8110 combined (Combined Footing) | As,min, C1 band (mm²) | D129 | 2386 | 2375 | -0.44 % |  |
| BS 8110 combined (Combined Footing) | Transverse M, C2 (kN·m) | D138 | 502.3 | 502.3 | +0.00 % |  |
| BS 8110 combined (Combined Footing) | As, C2 band (mm²) | D142 | 1465 | 1472 | +0.48 % |  |
| BS 8110 combined (Combined Footing) | As,min, C2 band (mm²) | D143 | 3234 | 3223 | -0.33 % |  |
| EC2 pad (1 Pad) | M at the column face (kN·m) | B32 | 390.9 | 390.9 | +0.00 % |  |
| EC2 pad (1 Pad) | As, outer layer (mm²) | B36 | 1785 | 1746 | -2.17 % | D530 |
| EC2 pad (1 Pad) | As, inner layer (mm²) | B36 | 1785 | 1799 | +0.81 % |  |
| EC2 pad (1 Pad) | As,min (mm²) | B37 | 1863 | 1880 | +0.89 % |  |
| EC2 pad (1 Pad) | VEd at d, outer layer (kN) | B45 | 368.3 | 360.6 | -2.11 % | D530 |
| EC2 pad (1 Pad) | VEd at d, inner layer (kN) | B45 | 368.3 | 370.9 | +0.70 % |  |
| EC2 pad (1 Pad) | vEd,0 at the face (N/mm²) | B59 | 1.981 | 1.966 | -0.75 % |  |
| EC2 pad (1 Pad) | vRd,max = 0.4 ν fcd (N/mm²) | B60 | 3.6 | 3.6 | +0.00 % |  |
| EC2 pad (1 Pad) | Punching vEd (N/mm²) | B57 | 0.078 | 0.6168 | +690.68 % | PUNCH |
| EC2 strip (4 Strip) | d (mm) | B29 | 194 | 194 | +0.00 % |  |
| EC2 strip (4 Strip) | M at the wall face (kN·m/m) | B30 | 7.024 | 7.024 | -0.00 % |  |
| EC2 strip (4 Strip) | As (mm²/m) | B35 | 87.62 | 87.66 | +0.05 % |  |
| EC2 strip (4 Strip) | As,min (mm²/m) | B36 | 262.3 | 258.8 | -1.35 % |  |
| EC2 strip (4 Strip) | VEd at d (kN/m) | B43 | 17.7 | 17.7 | +0.00 % |  |
| EC2 strip (4 Strip) | vRd,c (N/mm²) | B49 | 0.495 | 0.495 | -0.00 % |  |
| EC2 combined (2 Combined) | Hogging M (kN·m) | B39 | 898.3 | 898.3 | +0.00 % |  |
| EC2 combined (2 Combined) | Sagging M (kN·m) | B40 | 186.8 | 102.4 | -45.18 % | SAG_CENTRE |
| EC2 combined (2 Combined) | As, top (mm²) | B47 | 2619 | 2589 | -1.14 % |  |
| EC2 combined (2 Combined) | As,min, longitudinal (mm²) | B48 | 2244 | 2241 | -0.16 % |  |
| EC2 combined (2 Combined) | VEd at d, inner face of B (kN) | B63 | 514.2 | 509.2 | -0.97 % |  |
| EC2 combined (2 Combined) | Transverse M under B (kN·m) | B75 | 220.7 | 220.7 | -0.00 % |  |
| EC2 combined (2 Combined) | As, B band (mm²) | B77 | 659.4 | 651.7 | -1.17 % |  |
| EC2 combined (2 Combined) | As,min, B band (mm²) | B78 | 2311 | 2539 | +9.89 % | BAND |
| EC2 strap (3 Strap) | R1 (Gk + Qk) (kN) | B34 | 1038 | 1038 | -0.00 % |  |
| EC2 strap (3 Strap) | R1, ULS (kN) | B44 | 1454 | 1482 | +1.96 % |  |
| EC2 strap (3 Strap) | Strap hogging M (kN·m) | B47 | 840 | 819 | -2.50 % | STRAP_SW |
| EC2 strap (3 Strap) | As, strap (mm²) | B54 | 2221 | 2162 | -2.66 % | STRAP_SW |
| EC2 strap (3 Strap) | Strap shear (kN) | B48 | 193.8 | 963.5 | +397.05 % | STRAP_V |
| EC2 strap (3 Strap) | Pad transverse M (kN·m/m) | B70 | 180.5 | 184 | +1.96 % |  |
| EC2 strap (3 Strap) | Pad As (mm²/m) | B72 | 824 | 822 | -0.24 % |  |

## 3. Differences over 2 % and their causes

Every cause below is proved by a test in `test_foundation_sheets.py` (the test name contains
the cause code).

| Code | Cases | Class | Cause | Proof |
|---|---|---|---|---|
| M_SLS | BS 8110 pad q,max / q,min (+2.3 / −2.5 %) | Method choice | The engine sizes with the ULS base moment, 58 kN·m (founder rule, conservative). The sheet uses the service moment, 30 + 10 = 40 kN·m. | With My = 40 kN·m the engine gives 174.93 / 157.16 kN/m², the sheet's values. |
| FACE | BS 8110 pad: v at the column face (+11.5 %) | Method choice (founder, 2026-12-16) | Cl. 3.7.6.4: the engine checks the column-face stress with Veff from equation 25 on the column perimeter, x = the column side parallel to the bending axis (400 mm). The sheet checks the face with Nu alone. | Veff = 1900 + 1.5 × 58 / 0.4 = 2117.5 kN. With the base moment set to 0 the engine gives the sheet's 2.2238 N/mm². |
| SAG_CENTRE, SAG | Combined sagging M and bottom As: BS 8110 (−31.6 %), EC2 (−45 %) | Method choice | The engine takes the sagging moment at the column faces. Both sheets take it at the column centre, which is conservative. | The engine's own line load gives 548.98 kN·m (BS) and 186.79 kN·m (EC2) at the column centre. The engine's BS flexure at 548.98 kN·m gives the sheet's As within 0.25 %. |
| D530 | EC2 pad: outer-layer As (−2.2 %) and VEd (−2.1 %) | Sheet simplification | The sheet takes one depth, d = h − c − 1.25φ = 530 mm, for both layers. The engine uses each layer's own depth: 542 mm outer, 526 mm inner. The inner layer agrees within 0.8 %. | At d = 530 mm the engine's flexure gives 1784.9 mm² and its pressure field gives VEd = 368.31 kN, the sheet's values. |
| PUNCH | EC2 pad punching vEd (0.078 against 0.617 N/mm²) | Method choice | The sheet checks only the basic control perimeter at 2d. The engine searches 0.5d to 2d, as EN 1992-1-1 cl. 6.4.4(2) requires for foundations, and reports the worst perimeter (0.75d). It passes there with vRd,c × 2d/a. | At a = 2d with d = 530 mm, (N − q A) / (u d) = 0.0780 N/mm², the sheet's value. |
| BAND | EC2 combined: As,min of the band under B (+9.9 %) | Method choice, both VERIFY | The engine's transverse band is the column plus 1.5d each side, cut at the footing end: 2322 mm. The sheet takes c + 2d = 2110 mm. Both are practice rules; EN 1992-1-1 gives none. The required As in the band agrees within 1.2 %. | With the sheet's band width and d, the engine's minimum-steel rule gives the sheet's 2310.7 mm². The remaining −1.3 % is fctm: 2.565 from EN 1992-1-1 Table 3.1, against the sheet's rounded 2.6. |
| STRAP_SW | EC2 strap hogging M (−2.5 %) and its As (−2.7 %) | Sheet simplification | The sheet leaves out the strap's self-weight. The engine adds it to R1 (ULS R1 1482.4 against 1453.8 kN, +2.0 %). The higher pressure under the pad lowers the hogging peak. | With no self-weight the engine gives 840.0 kN·m at x = 1733 mm, the sheet's values. The engine's flexure at 840 kN·m gives the sheet's As within 0.05 % (0.87 against 1/1.15). |
| STRAP_V | EC2 strap shear (963.5 against 193.8 kN) | Method choice | The engine takes the largest shear from the boundary column's inner face outwards, inside the pad too. The sheet checks only between the pads. | Between the pads, with no self-weight, the engine's strap gives R1 − P1 = 193.85 kN, the sheet's value. |

Other differences under 2 %, noted:

- **BS 8110 strip q (+1.1 %).** The engine puts backfill over the full width; the sheet puts
  it over B − t only. The engine's figure is conservative.
- **EC2 pad face stress (−0.75 %).** The engine uses the mean of the two layers' depths (534
  mm); the sheet uses its single 530 mm.
- **EC2 As,min (−1.35 %).** fctm 2.565, against the sheet's 2.6.
- **EC2 strap pad M (+2.0 %).** The engine's R1 includes the strap's self-weight.

Found in the sheets (not engine matters):

- **EC2 pad sheet: Y16 at 276 mm.** This spacing exceeds the Table 7.3N crack-control spacing
  that the engine checks (232 mm at σs = 214 N/mm²). The case is run with Y16 @ 225.
- **EC2 strap sheet: shear without links.** The sheet shows "FAIL" between the pads and
  provides minimum links. The engine designs the links (φ10 @ 125 at the column face).
- **EC2 sheets: sizing.** The sheets size plans with a 1.1 self-weight factor. Plan sizes are
  not compared; each case is given the sheet's size.

## 4. Engine against the independent hand calculation

`foundation_hand_calc.py` imports nothing from the engine. From the engine it takes only:

- the bar sizes chosen, which set d;
- the steel provided, which sets vc / VRd,c.

The hand calculation covers:

- the strip moment and shear at d;
- the combined footing as a beam on a linear soil pressure: the hogging moment at zero shear,
  found by bisection; sagging at the faces; shears at d; the transverse moment N(B − c)²/8B;
- the strap R1 from moments about column 2 with the strap's self-weight; the hogging moment
  at zero shear in the pad; the shear from the column face; the pad's transverse moment.

The As and vc / VRd,c formulas are typed out again for each code.

The one value that is not exact: the EC2 band As of the BS 8110 sheet geometry, +0.24 %. The
hand calculation's band depth is h − c − φx − φy/2 from the bar sizes. The engine's band
width follows its own settled d, so the widths differ by a few millimetres.

| Case | Code | Quantity | Engine | Hand | Diff. |
|---|---|---|---|---|---|
| Strip (BS8110 sheet, B 1200) | BS8110 | d (mm) | 344 | 344 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | BS8110 | M at the wall face (kN·m/m) | 29.991 | 29.991 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | BS8110 | V at d from the face (kN/m) | 35.955 | 35.955 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | BS8110 | As (mm²/m) | 229.43 | 229.43 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | BS8110 | vc / VRd,c (N/mm² / kN) | 0.38204 | 0.38204 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | d, top (mm) | 840 | 840 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | Hogging M (kN·m) | 984.96 | 984.96 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | As, top (mm²) | 3085.7 | 3085.7 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | Sagging M at a face (kN·m) | 375.31 | 375.31 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | V at d, inner faces (kN) | 720.3 | 720.3 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | V at d, outer faces (kN) | 152.54 | 152.54 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | Transverse M, C1 (kN·m) | 372.31 | 372.31 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | Transverse M, C2 (kN·m) | 502.25 | 502.25 | +0.0000 % |
| Combined (BS8110 sheet) | BS8110 | As, C2 band (mm²) | 1611.8 | 1611.8 | +0.0000 % |
| Strip (EC2 sheet, B 900) | BS8110 | d (mm) | 194 | 194 | +0.0000 % |
| Strip (EC2 sheet, B 900) | BS8110 | M at the wall face (kN·m/m) | 7.3406 | 7.3406 | +0.0000 % |
| Strip (EC2 sheet, B 900) | BS8110 | V at d from the face (kN/m) | 18.496 | 18.496 | +0.0000 % |
| Strip (EC2 sheet, B 900) | BS8110 | As (mm²/m) | 99.574 | 99.574 | +0.0000 % |
| Strip (EC2 sheet, B 900) | BS8110 | vc / VRd,c (N/mm² / kN) | 0.46614 | 0.46614 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | d, top (mm) | 840 | 840 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | Hogging M (kN·m) | 941.11 | 941.11 | -0.0000 % |
| Combined (EC2 sheet) | BS8110 | As, top (mm²) | 2948.3 | 2948.3 | -0.0000 % |
| Combined (EC2 sheet) | BS8110 | Sagging M at a face (kN·m) | 107.27 | 107.27 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | V at d, inner faces (kN) | 533.5 | 533.5 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | Transverse M, C1 (kN·m) | 176 | 176 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | Transverse M, C2 (kN·m) | 231.24 | 231.24 | +0.0000 % |
| Combined (EC2 sheet) | BS8110 | As, C2 band (mm²) | 742.11 | 742.11 | +0.0000 % |
| Strap (EC2 sheet) | BS8110 | R1, SLS Gk + Qk (kN) | 1038.5 | 1038.5 | -0.0000 % |
| Strap (EC2 sheet) | BS8110 | Strap hogging M (kN·m) | 859.04 | 859.04 | +0.0000 % |
| Strap (EC2 sheet) | BS8110 | Strap shear (kN) | 1009.7 | 1009.7 | +0.0000 % |
| Strap (EC2 sheet) | BS8110 | As, strap (mm²) | 2486.1 | 2486.1 | +0.0000 % |
| Strap (EC2 sheet) | BS8110 | Pad transverse M (kN·m/m) | 192.6 | 192.6 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | EC2 | d (mm) | 344 | 344 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | EC2 | M at the wall face (kN·m/m) | 28.668 | 28.668 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | EC2 | V at d from the face (kN/m) | 34.369 | 34.369 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | EC2 | As (mm²/m) | 201.76 | 201.76 | +0.0000 % |
| Strip (BS8110 sheet, B 1200) | EC2 | vc / VRd,c (N/mm² / kN) | 140.86 | 140.86 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | d, top (mm) | 842 | 842 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | Hogging M (kN·m) | 941.74 | 941.74 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | As, top (mm²) | 2707.9 | 2707.9 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | Sagging M at a face (kN·m) | 358.62 | 358.62 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | V at d, inner faces (kN) | 687.32 | 687.32 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | Transverse M, C1 (kN·m) | 356.02 | 356.02 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | Transverse M, C2 (kN·m) | 480.03 | 480.03 | +0.0000 % |
| Combined (BS8110 sheet) | EC2 | As, C2 band (mm²) | 1410.4 | 1407 | +0.2427 % |
| Strip (EC2 sheet, B 900) | EC2 | d (mm) | 194 | 194 | +0.0000 % |
| Strip (EC2 sheet, B 900) | EC2 | M at the wall face (kN·m/m) | 7.0242 | 7.0242 | +0.0000 % |
| Strip (EC2 sheet, B 900) | EC2 | V at d from the face (kN/m) | 17.698 | 17.698 | +0.0000 % |
| Strip (EC2 sheet, B 900) | EC2 | As (mm²/m) | 87.66 | 87.66 | +0.0000 % |
| Strip (EC2 sheet, B 900) | EC2 | vc / VRd,c (N/mm² / kN) | 96.025 | 96.025 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | d, top (mm) | 840 | 840 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | Hogging M (kN·m) | 898.33 | 898.33 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | As, top (mm²) | 2589.2 | 2589.2 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | Sagging M at a face (kN·m) | 102.39 | 102.39 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | V at d, inner faces (kN) | 509.25 | 509.25 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | Transverse M, C1 (kN·m) | 168 | 168 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | Transverse M, C2 (kN·m) | 220.73 | 220.73 | +0.0000 % |
| Combined (EC2 sheet) | EC2 | As, C2 band (mm²) | 651.71 | 651.71 | +0.0000 % |
| Strap (EC2 sheet) | EC2 | R1, SLS Gk + Qk (kN) | 1038.5 | 1038.5 | -0.0000 % |
| Strap (EC2 sheet) | EC2 | Strap hogging M (kN·m) | 818.96 | 818.96 | +0.0000 % |
| Strap (EC2 sheet) | EC2 | Strap shear (kN) | 963.52 | 963.52 | +0.0000 % |
| Strap (EC2 sheet) | EC2 | As, strap (mm²) | 2162.2 | 2162.2 | +0.0000 % |
| Strap (EC2 sheet) | EC2 | Pad transverse M (kN·m/m) | 184.02 | 184.02 | -0.0000 % |

## 5. Changes made after this verification

**1. Moment term on the punching perimeter.** BS 8110 pad punching now adds it (founder,
2026-12-16). The founder's sheet had shown v 4 % above the engine's. Cl. 3.11.3.4 b) refers to
cl. 3.7.6, and the engine now uses cl. 3.7.6.2, equation 25: Veff = V (1 + 1.5 M / (V x)). Here
x is the perimeter side parallel to the axis of bending, and M is the column base moment. Each
axis is taken on its own and the worse governs; the 1.15V flat-slab shortcut is not used. The
term applies to pads and to the punching round each column of combined and strap footings.
The sheet's Veff (1097.32 kN) and v (0.2566 N/mm², D112, D113) now agree exactly.

Designs changed, 4-storey building, BS 8110, pads with founding depth 1.5 m: only five
utilisations, where punching governs. Sizes, bars and status are unchanged.

| Pad | Utilisation before | Utilisation after |
|---|---|---|
| F2, F8 | 0.84 | 0.89 |
| F4, F6 | 0.91 | 0.93 |
| F5 | 0.98 | 0.99 |

The corner pads, whose punching perimeter falls outside the pad, are unchanged, and so are
EC2 designs. The building's combined (C1 + C2) and strap (C4 + C5) footings are unchanged too,
because other checks govern them.

**2. Face check and free edges (founder, 2026-12-16).**

- **Face check (cl. 3.7.6.4).** The column-face stress uses Veff from equation 25, with x =
  the column side parallel to the bending axis.
- **Flush ends of combined footings (cl. 3.7.6.3).** At an open end, on both the punching
  perimeter and the face:
  - bending about the cross axis, which is parallel to the free edge: Veff = 1.25 V;
  - bending about the footing axis, which is perpendicular to it: Veff = V (1.25 + 1.5 M / (V x))
    (equation 26).

  A flush column with no base moment takes 1.25 V. This is the flat-slab edge clause, applied
  to footings through cl. 3.11.3.4 b); the founder decided it on 2026-12-16, citing inherent
  moment transfer at an edge.
- **Sheet comparison.** The BS pad face stress is now classified FACE: +11.5 % against the
  sheet's face check with Nu alone.
- **Designs changed.** None in the 4-storey building (both codes): the face checks do not
  govern, and neither the building's combined footing nor its strap has a flush column. The
  combined footing projects 157 mm beyond C1's centre. Only footings with a flush end change,
  for example the unit-test case with a flush C1 (`test_combined.py`, case B). There the
  column-face stress rises by 25 %, and so does the punching shear (0.408 → 0.510 N/mm²,
  against vc 0.402; it already failed).
- **Recorded UI session.** `foundation-design-session.json` was re-recorded. Only F1's
  column-face stress changed: 0.18 → 0.29 N/mm², against a limit of 4.38. No status or
  utilisation changed.

## 6. Open

- **Published examples.** One combined footing per code, and the BS 8110 pad: the book and
  page are pending from the founder.
