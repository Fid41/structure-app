
# Detailing: bond, anchorage, laps, bends and curtailment (for spec 25)

Transcribed from the founder's BS 8110-1:1997 copy (BSI print 27 May 2002), pages 89–98. Figures 3.24 and 3.25
were read from the drawn figures; the founder confirms them against the printed pages.

## Cl. 3.12.8.3–3.12.8.4 — anchorage bond

- fb = Fs / (π φe l) (equation 48); φe = bar size, or the equivalent diameter for a bundle.
- fbu = β √fcu (equation 49). β from Table 3.26 for bars in tension in slabs, or in beams with at least the
  minimum links of Table 3.7 (values include γm = 1.4).

### Table 3.26 — bond coefficient β

| Bar type | Tension | Compression |
|---|---|---|
| Plain | 0.28 | 0.35 |
| Type 1 deformed | 0.40 | 0.50 |
| Type 2 deformed | 0.50 | 0.63 |
| Fabric (cl. 3.12.8.5) | 0.65 | 0.81 |

Beams WITHOUT the minimum links of Table 3.7: use the plain-bar β whatever the bar type (not for slabs).

Anchorage length from the two equations: l = (fs·φ)/(4·fbu), with fs the stress to be developed
(0.87fy under Amd 3, γms 1.15; 0.95fy under the 1997 original). See the note under Table 3.27.

## Table 3.27 — anchorage and lap lengths as multiples of bar size (as printed)

Columns: Grade 250 plain · Grade 460 plain · Grade 460 deformed type 1 · Grade 460 deformed type 2 · Fabric.

| fcu | Row | 250 plain | 460 plain | 460 type 1 | 460 type 2 | Fabric |
|---|---|---|---|---|---|---|
| 25 | Tension anchorage and lap | 43 | 79 | 55 | 44 | 34 |
| 25 | 1.4 × tension lap | 60 | 110 | 77 | 62 | 48 |
| 25 | 2.0 × tension lap | 85 | 157 | 110 | 88 | 68 |
| 25 | Compression anchorage | 34 | 63 | 44 | 35 | 28 |
| 25 | Compression lap | 43 | 79 | 55 | 44 | 34 |
| 30 | Tension anchorage and lap | 39 | 72 | 50 | 40 | 31 |
| 30 | 1.4 × tension lap | 55 | 100 | 70 | 56 | 44 |
| 30 | 2.0 × tension lap | 78 | 143 | 100 | 80 | 62 |
| 30 | Compression anchorage | 32 | 58 | 40 | 32 | 25 |
| 30 | Compression lap | 39 | 72 | 50 | 40 | 31 |
| 35 | Tension anchorage and lap | 36 | 67 | 47 | 38 | 29 |
| 35 | 1.4 × tension lap | 51 | 93 | 65 | 52 | 40 |
| 35 | 2.0 × tension lap | 72 | 133 | 93 | 75 | 57 |
| 35 | Compression anchorage | 29 | 53 | 38 | 30 | 23 |
| 35 | Compression lap | 36 | 67 | 47 | 38 | 29 |
| 40 | Tension anchorage and lap | 34 | 62 | 44 | 35 | 27 |
| 40 | 1.4 × tension lap | 48 | 87 | 61 | 49 | 38 |
| 40 | 2.0 × tension lap | 68 | 124 | 81 | 70 | 54 |
| 40 | Compression anchorage | 27 | 50 | 35 | 28 | 22 |
| 40 | Compression lap | 34 | 62 | 44 | 35 | 27 |

Notes for the engine (Claude's analysis, VERIFY):
1. The table is consistent with fs = 0.95fy (the 1997 original, γms 1.05): e.g. type 2, fcu 40:
   437 / (4 × 0.50 × √40) = 34.5 → 35. Under Amd 3 (γms 1.15, fs = 0.87fy ≈ 400) the same formula gives 31.6.
   Recommendation: compute l from equations 48/49 with fs = fy/γms for the project's edition, and use the table
   only as a check against the 1997 original.
2. Likely misprint: fcu 40, type 1, "2.0 × tension lap" is printed 81, but 2.0 × 44 = 88 (and the 1.4 × row,
   61, is 1.4 × 44 = 61.6 rounded down). Computing from the formula avoids depending on the printed value.

## Cl. 3.12.8.6 — anchorage of links

A link is fully anchored if it passes round a bar at least its own size through 90° and continues 8 × its own
size, or through 180° and continues 4 × its own size. Bend radius ≥ twice the manufacturer's test-bend radius.

## Cl. 3.12.8.8 — column starters in bases

Compression bond of starters need not be checked if the starters extend to the level of the bottom
reinforcement and the base is designed to cl. 3.11.

## Cl. 3.12.8.9–3.12.8.15 — laps

- Place laps away from high stress where possible; stagger them.
- 3.12.8.11 Minimum lap: ≥ 15φ and ≥ 300 mm for bars; ≥ 250 mm for fabric.
- 3.12.8.12 Limited cover: where both bars exceed size 20 and cover < 1.5 × the smaller bar, links throughout
  the lap, ≥ ¼ of the smaller bar, at ≤ 200 mm.
- 3.12.8.13 Tension laps: at least the design tension anchorage length (unequal bars: based on the smaller).
  a) at the top of a section as cast with cover < 2φ: × 1.4;
  b) at a corner with cover to either face < 2φ, or clear distance between adjacent laps < max(75 mm, 6φ): × 1.4;
  c) both a) and b): × 2.0.
- 3.12.8.14 At laps, the sum of bar sizes in a layer ≤ 40 % of the section breadth at that level.
- 3.12.8.15 Compression laps: ≥ 1.25 × the compression anchorage length.

## Cl. 3.12.8.22–3.12.8.25 — hooks and bends

- 3.12.8.22: hooks and bends only to meet design needs, and to conform to BS 8666.
- 3.12.8.23 Effective anchorage of a hook or bend (the length from the start of the bend to 4φ past its end):
  a) 180° hook: the greater of 8 × internal radius (max 24φ) and the actual length of bar in the hook incl.
     the straight part;
  b) 90° bend: the greater of 4 × internal radius (max 12φ) and the actual length of bar.
  Bar beyond 4φ past the bend, within the concrete, may also count.
- 3.12.8.24 Minimum radius: ≥ 2 × the manufacturer's test-bend radius, and enough that the bearing stress
  of 3.12.8.25 is not exceeded.
- 3.12.8.25: bearing inside a bend Fbt/(r·φ) ≤ 2fcu / (1 + 2φ/ab) (equation 50, γm 1.5 included); ab = c/c
  spacing perpendicular to the bend plane, or cover + φ for a bar next to a face. Not needed where the bar does
  not extend (or is not stressed) beyond 4φ past the end of the bend.

## Cl. 3.12.9 — curtailment and anchorage (general rules)

- 3.12.9.1: except at end supports, every bar extends beyond its theoretical cut-off point by at least the
  greater of d and 12φ; and for tension bars one of: a) an anchorage length for 0.95fy from the point where it
  is no longer needed; b) to where the shear capacity is ≥ 2 × the design shear; c) to where the continuing bars
  provide ≥ 2 × the area needed for the moment there.
- 3.12.9.2: a bar is no longer required where the resistance of the continuing bars equals the design moment.
- 3.12.9.3: stagger curtailment of large numbers of bars.
- 3.12.9.4 Simply supported end — each tension bar anchored by one of:
  a) 12φ effective anchorage beyond the support centre-line, no bend or hook starting before the centre-line;
  b) 12φ + d/2 from the support face, no bend or hook starting before d/2 from the face;
  c) slabs where v at the face < vc/2: a straight length beyond the centre-line of max(⅓ support width, 30 mm).

## Cl. 3.12.10 — simplified curtailment

- 3.12.10.1: the simplified rules don't necessarily satisfy the tie provisions of 3.12.3. Where a cantilever
  extends beyond an end support, the top steel of the adjacent span must extend beyond the point of
  contraflexure.
- 3.12.10.2 Beams (Figure 3.24) — conditions: a) predominantly uniformly distributed loads; b) continuous
  beams with approximately equal spans.
- 3.12.10.3 Slabs (Figure 3.25) — conditions: a) predominantly uniformly distributed loads; b) continuous
  slabs designed for the single load case (all spans loaded) with approximately equal spans. End supports of
  slabs assumed simple: see 3.12.10.3.2 (top steel ½ of mid-span bottom steel, ≥ minimum, extending
  ≥ 0.15l or 45φ).

### Figure 3.24 — simplified detailing rules for beams (read from the figure)

l = effective span, d = effective depth, φ = bar size. Distances "from the face" are from the face of the
support; the effective span starts at the support centre-line.

a) Continuous member, approximately equal spans:
- Top steel (reinforcement for maximum hogging moment): 100 % to 0.15l from the face, but not less than 45φ;
  60 % to 0.25l from the face; 20 % continuous through the span.
- Bottom steel (reinforcement for maximum sagging moment): 100 % stops 0.15l from the support (0.1l at an
  end support); 30 % continues into the support (the figure shows it ending within d/2 of the support
  centre-line region — confirm against the printed figure).

b) Simple support:
- Bottom: 100 % stops 0.08l from the face; 50 % continues to the support with 12φ or equivalent anchorage,
  ending within d/2 of the face region as drawn.

c) Cantilever (length l):
- Top: 100 % to l/2 from the face, but not less than 45φ; 50 % to the end of the cantilever.

### Figure 3.25 — simplified detailing rules for slabs (read from the figure)

a) Continuous member, approximately equal spans, simplified (single) load arrangement:
- Top: 100 % to 0.15l from the face, but not less than 45φ; 50 % to 0.3l from the face.
- Bottom: 100 % stops 0.2l from the support (measured from the centre-line as drawn); 40 % continues into
  the support.

b) Simply supported end:
- Bottom: 100 % stops 0.1l from the support face as drawn; 40 % continues to the support with 12φ or
  equivalent anchorage, ending within d/2 of the face as drawn.

c) Cantilever (length l):
- Top: 100 % to l/2 from the face, but not less than 45φ; 50 % to the end of the cantilever.

Founder to confirm on the printed figures: where each dimension is measured from (face or centre-line) for the
bottom-steel cut-offs in a) and b) of both figures.
