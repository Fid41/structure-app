# 05 – Quick Beam Form and Calc Panel

> Build units: 2.7 · Depends on: 01, 03, 04

## 1. Goal
Show, for the first time, a real engineering result in the app: the user enters a beam and sees its full, traceable calculation in the right-hand calc panel. The calc panel built here is the **same one** used for every element later.

## 2. Design
- **Quick Beam form** (temporary dev and test screen, kept as "Quick Design" later): spans, supports, b, h, flange (optional), fcu, fy, cover, dead and imposed UDL and point loads, design code.
- Engine endpoint: `POST /api/v1/quick/beam` returns analysis summary + DesignResult.
- **Calc panel:**
  - Header: element ID, code badge, overall StatusBadge
  - **Failures first:** each failing step in red with ✗, its clause, and suggestion buttons. A suggestion button fills the form field; it never applies silently.
  - Then collapsible groups: Analysis · Flexure · Shear · Deflection · Detailing
  - Each step: title · clause (muted) · formula · substituted values (mono font) · result with unit · ✓/✗
  - Diagrams: a small BMD and SFD (envelope) above the groups
  - Copy button per step and "Copy all" (plain text)

## 3. Implementation

### Step 1: Quick beam endpoint
```
Add POST /api/v1/quick/beam with Pydantic input/output (spec 05 §2). Convert
display units (kN, m) to internal (N, mm) at the boundary. Run analysis
(spec 03) then BS 8110 design (spec 04). Regenerate the TS client.
```

### Step 2: Calc panel component
```
Build /ui/src/features/calc-panel/CalcPanel.tsx rendering a DesignResult per
spec 05 §2: failures first, grouped collapsible steps, mono font for formulas
and numbers, StatusBadge, copy buttons. Component tests with a sample result
containing pass, fail and info steps.
```

### Step 3: BMD/SFD mini diagrams
```
Add simple SVG envelope diagrams (moment and shear) above the groups, using the
station data from the engine. Label max values. No calculations in the UI —
only plotting returned numbers.
```

### Step 4: Quick beam form
```
Build the Quick Beam form under Sidebar → "Quick Design → Beam". Submit calls the
endpoint and opens the CalcPanel. Suggestion buttons fill the related input and
highlight it; user must re-submit.
```

## 4. Dependencies
- Specs: 01, 03, 04

## 5. Scope limits
- No project saving (spec 08)
- No canvas (spec 09)
- The UI only displays engine numbers and never calculates

## 6. Check when done
- [ ] Entering a textbook beam shows the same numbers as the textbook
- [ ] Failures appear at the top in red with clause and suggestions
- [ ] Clicking a suggestion fills the form but does not re-run until the user submits
- [ ] The BMD/SFD peak labels match the engine values
- [ ] Works in light and dark mode
- [ ] progress-tracker.md updated for unit 2.7
