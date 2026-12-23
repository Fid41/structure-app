# 26 – Member Drawings (Generate, Edit, Print)

> Build units: 6.3–6.5 · Depends on: 25

## 1. Goal
Generate reinforcement detail drawings for beams, slabs, columns and foundations. Let users edit them **parametrically inside the app** and print them to PDF.

## 2. Design
- **Drawing scene** (engine): vector primitives (line, polyline, arc, circle, text, dimension, hatch, bar symbol, leader) in drawing units, grouped into views.
- **Views per element:**
  - Beam: longitudinal elevation with bars, laps and links + cross-sections at supports and midspan
  - Slab: plan with bottom/top bar zones and annotations (e.g. Y12-01-200 B1)
  - Column: elevation with lap zone + cross-section with bar layout and links
  - Foundation: plan + section
- Labels use the BBS bar marks (spec 25).
- **Parametric edits** (stored in `drawing_edits`): move a label, annotation or dimension; edit notes; title block fields; scale; which views to show. **Changing bar size, number or spacing is a design edit**: it goes back to the engine, is re-checked, and may trigger the override flow (spec 23).
- **Sheet:** A3/A4 landscape, title block (company, project, drawing title, number, revision, scale, drawn/checked/date), scale bar, general notes (cover, concrete grade, lap rule). Black-and-white safe.
- The same scene feeds PDF now and DXF export in v1.1.

## 3. Implementation

### Step 1: Scene generator (unit 6.3)
```
engine/drawings/: scene model + generators for beam, slab, column, foundation
views using detailing data. Snapshot tests (scene JSON) for fixture elements.
```

### Step 2: Drawing editor (unit 6.4)
```
/ui/src/features/drawings: render scene in Konva; drag labels/annotations/
dimensions; edit notes and title block; save to drawing_edits. Bar changes route
through the engine re-check and override flow.
```

### Step 3: PDF output (unit 6.5)
```
engine/reports/drawing_pdf.py: render scene with sheet, title block, scale bar,
notes. Batch print selected members to one PDF.
```

## 4. Dependencies
- Specs: 25 (bar marks, detailing), 23 (override flow)

## 5. Scope limits
- **No freehand CAD**: no drawing arbitrary lines
- DXF export pulled forward from v1.1 into v1 (unit 6.6, founder 2026-12-23): the same scenes at 1:1 in mm, six layers (S-OUTLINE, S-BARS, S-DIMENSIONS, S-TEXT, S-LEADERS, S-GRID), dimensions with architectural ticks as the PDF
- No general arrangement (GA) floor plans in v1 (later)

## 6. Check when done
- [ ] Drawings for every fixture element generate without overlaps you can't fix by dragging
- [ ] Bar marks match the BBS
- [ ] Changing a bar on a drawing re-checks the design
- [ ] Label moves and notes persist after reopening
- [ ] The PDF prints at the correct scale, readable in black and white
- [ ] progress-tracker.md updated for units 6.3–6.5
