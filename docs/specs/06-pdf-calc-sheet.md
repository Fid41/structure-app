# 06 – PDF Calc Sheet

> Build units: 2.8 · Depends on: 04, 05

## 1. Goal
Produce an approval-ready PDF calc sheet for one element. It must look like a careful engineer's hand calculation, so a reviewer can follow and sign it.

## 2. Design
- Generated in the engine with **ReportLab** (decision D2), from the same DesignResult as the calc panel.
- A4 portrait. Margins 20 mm.
- **Header on every page:** company/logo placeholder · project · element ID · design code · engineer · checked by · date · page X of Y.
- **Body:**
  1. Element summary: geometry, materials, cover, exposure
  2. Assumptions (braced, no redistribution, etc.)
  3. Analysis summary with BMD/SFD (drawn vector in ReportLab)
  4. Steps in three columns: *Reference (clause)* · *Calculation (formula → substituted → result)* · *Output (✓/✗)*
  5. Summary: chosen reinforcement, utilisation per check, overall status
- Failures and overrides print in red **and** with ✗ text, so they are readable in black and white.
- Footer disclaimer: "Results must be checked by a qualified engineer."

## 3. Implementation

### Step 1: Report layout module
```
Create engine/reports/calc_sheet.py using ReportLab. Implement header/footer,
page numbering "Page X of Y", three-column step table, mono font for formulas.
Embed fonts (Inter, JetBrains Mono) for offline use.
```

### Step 2: Diagrams in PDF
```
Draw moment and shear envelope diagrams as vector graphics from station data,
with max values labelled.
```

### Step 3: Endpoint and UI button
```
Add POST /api/v1/reports/calc-sheet (input: element result) returning PDF bytes.
In the calc panel add "Export PDF"; save via Electron's save dialog.
Snapshot test: generate PDF for a fixed example and compare extracted text.
```

## 4. Dependencies
- Specs: 04, 05
- Libraries: reportlab

## 5. Scope limits
- One element per PDF here. Multi-element reports come in spec 24.
- No drawings in the calc sheet (spec 26)
- No logo upload UI yet (placeholder only)

## 6. Check when done
- [ ] PDF numbers are identical to the calc panel
- [ ] Prints legibly in black and white
- [ ] Page X of Y is correct on multi-page sheets
- [ ] You (a practising engineer) would accept it for approval. Get a second opinion from a colleague.
- [ ] progress-tracker.md updated for unit 2.8
