# 18 – Beam Design in the Building Model

> Build units: 5.1 · Depends on: 04, 07, 15, 17

## 1. Goal
Design every beam in the building using its real loads from the takedown, and show each beam's calc when clicked on the canvas or in 3D.

## 2. Design
- Reuse the beam designers from specs 04 (BS 8110) and 07 (EC2). No new engineering.
- Input per beam line: envelope from spec 15, section and materials from the model, flange width from adjacent slabs (code rules for effective flange width; # VERIFY clauses).
- Results stored per beam with status, utilisation (max ratio across checks), reinforcement and calc trace.
- Click a beam → the calc panel shows: load sources · analysis · flexure · shear · deflection · detailing.
- Suggestions behave exactly as in spec 05: they open the property edit and never apply automatically.

## 3. Implementation

### Step 1: Connect designers to the model
```
In engine/design/beam_designer.py, take each beam line's envelope and model
properties, compute effective flange widths, call the active DesignCode's beam
design, store DesignResult. Include load-source CalcSteps at the top.
```

### Step 2: Calc panel on click
```
Canvas and 3D click on a beam opens the CalcPanel with its stored result.
Suggestion buttons open the properties panel with the field focused.
```

### Step 3: Verification on the fixture
```
Design all beams of the 4-storey fixture in both codes; compare 3 chosen beams
to hand calcs within 2%. Save evidence to /docs/verification/beams.md.
```

## 4. Dependencies
- Specs: 04, 07, 15, 17

## 5. Scope limits
- No new design rules here
- No automatic resizing

## 6. Check when done
- [ ] All beams in the fixture design without errors in both codes
- [ ] 3 beams match hand calcs within 2%
- [ ] Clicking any beam in 2D or 3D opens its calc
- [ ] Flange widths are shown as CalcSteps with clauses
- [ ] progress-tracker.md updated for unit 5.1
