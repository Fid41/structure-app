# BS 8666:2005 — shape codes, radii, end projections, tolerances (for spec 25)

Source: "BS 8666:2005 Shapes Guide" (CADS Information Guide, 11/01/2006), reproduced from BSI material, supplied
by the founder. Shape formulas transcribed from the drawn table (pages 3–7) and checked against the page images.
Notation: d = nominal bar size, r = minimum scheduling radius (Table 2), P = minimum end projection (Table 2),
R = specified radius. Dimensions in brackets ( ) are the FREE dimensions (they absorb cutting/bending deviations).
L = total length of bar measured along the centre line.

## Table 2 — minimum scheduling radii, former diameters and end projections

| d (mm) | r, min scheduling radius (mm) | M, min former diameter (mm) | P general, min 5d straight, incl. links with bend ≥ 150° (mm) | P links with bend < 150°, min 10d straight (mm) |
|---|---|---|---|---|
| 6 | 12 | 24 | 110 (a) | 110 (a) |
| 8 | 16 | 32 | 115 (a) | 115 (a) |
| 10 | 20 | 40 | 120 (a) | 130 |
| 12 | 24 | 48 | 125 (a) | 160 |
| 16 | 32 | 64 | 130 | 210 |
| 20 | 70 | 140 | 190 | 290 |
| 25 | 87 | 175 | 240 | 365 |
| 32 | 112 | 224 | 305 | 465 |
| 40 | 140 | 280 | 380 | 580 |
| 50 | 175 | 350 | 475 | 725 |

(a) For smaller bars the minimum end projection is governed by the practicalities of bending.
NOTE 1: because of spring-back the actual bend radius is slightly greater than half the former diameter.
NOTE 2: BS 4449:2005 grade B500A below 8 mm does not conform to BS EN 1992-1-1.
Observation (engine): r = 2d for d ≤ 16, and r = 3.5d for d ≥ 20 (70/20, 87.5/25, 112/32 …) — the table values govern.

## Table 3 — standard shapes and length formulas

| Code | Shape | L (along centre line) | Rules |
|---|---|---|---|
| 00 | straight | A | |
| 01 | stock length (new) | A | A indicative; delivery lengths by agreement (e.g. 6 m, 12 m) |
| 11 | one 90° bend (L-bar) | A + (B) − 0.5r − d | A, B ≥ P |
| 12 | one bend of radius R | A + (B) − 0.43R − 1.2d | A, B ≥ P and ≥ R + 6d |
| 13 | semicircular end (hook), B = bend diameter | A + 0.57B + (C) − 1.6d | B ≥ 2(r + d); A, C ≥ P and ≥ B/2 + 5d; Note 3 |
| 14 | one bend at an angle (new) | A + (C) − 4d | A, C ≥ P; Note 1 |
| 15 | one bend at an angle | A + (C) | A, C ≥ P; Note 1 |
| 21 | U-bar (two 90° bends, both legs same side) | A + B + (C) − r − 2d | A, C ≥ P |
| 22 | two 90° bends + semicircular end (new) | A + B + C + (D) − 1.5r − 3d | C ≥ 2(r + d); A, D ≥ P; D ≥ C/2 + 5d |
| 23 | two 90° bends, legs opposite sides (Z) (new) | A + B + (C) − r − 2d | A, B ≥ P |
| 24 | three-plane shape, A ⟂ (C) (new) | A + B + (C) | A and (C) at 90° to each other |
| 25 | two angled bends (trough) | A + B + (E) | A, B ≥ P; if E critical use 99; Note 1 |
| 26 | crank (two angled bends) | A + B + (C) | A, C ≥ P; Note 1 |
| 27 | 90° bend + angled bend (new) | A + B + (C) − 0.5r − d | A, C ≥ P; Note 1 |
| 28 | 90° bend + angled bend (new) | A + B + (C) − 0.5r − d | A, C ≥ P; Note 1 |
| 29 | two bends, one angled (new) | A + B + (C) − r − 2d | A, C ≥ P; Note 1 |
| 31 | three 90° bends | A + B + C + (D) − 1.5r − 3d | A, D ≥ P |
| 32 | three 90° bends (new) | A + B + C + (D) − 1.5r − 3d | A, D ≥ P |
| 33 | closed loop with two semicircular ends | 2A + 1.7B + 2(C) − 4d | A ≥ 12d + 30 mm; B ≥ 2(r + d); C ≥ P and ≥ B/2 + 5d; Note 3 |
| 34 | 90° + angled bends (new) | A + B + C + (E) − 0.5r − d | A, E ≥ P; Note 1 |
| 35 | 90° + angled bends (new) | A + B + C + (E) − 0.5r − d | A, E ≥ P; Note 1 |
| 36 | two 90° + one angled bend (new) | A + B + C + (D) − r − 2d | A, D ≥ P; Note 1 |
| 41 | four 90° bends (also flag link) | A + B + C + D + (E) − r − 2d | A, E ≥ P |
| 44 | four 90° bends | A + B + C + D + (E) − 2r − 4d | A, E ≥ P |
| 46 | four angled bends (trough with crank) | A + 2B + C + (E) | A, E ≥ P; Note 1 |
| 47 | open link with hooked ends (new) | 2A + B + 2(C) + 1.5r − 3d | (C) = (D) ≤ A, ≥ P; minimised: L = 2A + B + max(21d, 240) |
| 51 | closed rectangular link | 2(A + B + (C)) − 2.5r − 5d | (C) = (D) ≤ A or B, ≥ P; minimised: L = 2A + 2B + max(16d, 160) |
| 56 | closed link with a chamfered corner (new) | A + B + C + (D) + 2(E) − 2.5r − 5d | (E) = (F) ≤ B or C, ≥ P |
| 63 | closed link, ends overlapping on one side (new) | 2A + 3B + 2(C) − 3r − 6d | (C) = (D) ≤ A or B, ≥ P; minimised: L = 2A + 3B + max(14d, 150) |
| 64 | double link (new) | A + B + C + 2D + E + (F) − 3r − 6d | A, F ≥ P; Note 2 |
| 67 | curved bar of radius R | A | see clause 10 |
| 75 | circular hoop with lap B (new) | π(A − d) + B | B = lap |
| 77 | helix, C turns | Cπ(A − d) | if B (pitch) > A/5: L = C·√((π(A − d))² + B²) |
| 98 | isometric shape (new) | A + 2B + C + (D) − 2r − 4d | C, D ≥ P |
| 99 | any non-standard shape | to be calculated | dimensioned sketch; free dimension in ( ); Note 2 |

General rules under Table 3:
- r and P from Table 2 apply to all shape codes (cl. 7.6).
- If a standard shape is needed but a different dimension must absorb deviations, draw it and use code 99.
- Straight length between two bends ≥ 4d (Figure 6).
- NOTE 1: formulas for 14, 15, 25, 26, 27, 28, 29, 34, 35, 36 and 46 are approximate; for bend angles > 45° calculate
  the true centre-line length more accurately; near 90°, prefer code 99 with a dimensioned sketch.
- NOTE 2: five or more bends may be impractical within tolerances.
- NOTE 3: for shapes with straight and curved lengths (12, 13, 22, 33, 47) the largest practical mandrel is 400 mm.
- NOTE 4: stock lengths are limited (e.g. 6 m, 12 m).
- No shape code other than those in Table 3 may be used.

## Extracts 8.7–8.10

- 8.7: acute angles are dimensioned with tangential lines (Figure 4).
- 8.9 Cranks: overall offset ≥ 2d; angled length ≥ 10d (d ≤ 16) or ≥ 13d (d > 16).
- 8.10: shapes with two or more bends include a minimum 4d straight between the curved portions; the value x in
  Figure 6 ≥ 10d (d ≤ 16) or 13d (d > 16).

## Table 5 — tolerances (mm)

| Process | Tolerance |
|---|---|
| Cutting of straight lengths (incl. bars for later bending) | +25, −25 |
| Bending ≤ 1000 mm | +5, −5 |
| Bending > 1000 to ≤ 2000 mm | +5, −10 |
| Bending > 2000 mm | +5, −25 |
| Length of bars in fabric | ±25 or 0.5 % of the length, whichever is greater |
(a) Stock lengths (shape 01): per the product standard, e.g. BS 4449:2005.
The free dimension (in brackets) or the end anchorage absorbs permissible deviations.

## Table 6 — maximum radius for which a preformed radius is required

Bars to be bent to a radius larger than this are supplied straight (curvature obtained in placing).

| d (mm) | 6 | 8 | 10 | 12 | 16 | 20 | 25 | 32 | 40 | 50 |
|---|---|---|---|---|---|---|---|---|---|---|
| Radius (m) | 2.5 | 2.75 | 3.5 | 4.25 | 7.5 | 14 | 30 | 43 | 58 | (illegible in source) |

Note: the largest practical radius for continuous curves in shapes 12, 13, 22, 33 is 200 mm per Table 6 note 2
(Table 3 note 3 says 400 mm mandrel) — larger radii by a series of straights.

## Engine notes (Claude's, VERIFY)

1. For v1 beams and slabs the shapes needed are: 00 (straight), 01 (stock), 11 (L-bar end anchorage), 21 (U-bar,
   e.g. slab edge top bars / beam end U-bars), 13 (hooked end if used), 26 (crank, optional) and 51 (closed
   rectangular link). Column links: 51; column starter bars into bases: 11.
2. Link dimensions A and B are OUTSIDE dimensions of the link (section − 2 × cover to the link).
3. These radii are for BS 4449 B500 steel. Nigerian bars (fy 410) are scheduled with the same radii unless the
   project specifies otherwise — confirm with the founder.
4. Mass per metre = 0.00617 d² kg/m (d in mm), as agreed.
