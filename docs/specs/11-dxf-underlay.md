# 11 – DXF Underlay

> Build units: 3.9 · Depends on: 09

## 1. Goal
Let users import an architect's drawing as a background to **trace over**, so they don't retype the geometry. The underlay is reference only and never becomes structure.

## 2. Design
- Format: **DXF** (read with `ezdxf`). DWG is decision D1. Until it's decided, show "Save As DXF in AutoCAD" guidance.
- The engine parses lines, polylines, arcs, circles and text (INSERT blocks exploded for display) and returns simplified display geometry.
- On import, the user sets: drawing units (mm/m), a base point to align with grid A/1, rotation, and which layers are visible.
- One underlay per storey (the same DXF can be reused on several storeys).
- Display: greyed, locked, below the grids. Toggle with U. Opacity slider.
- **Snapping:** underlay endpoints and intersections are snappable, at lower priority than grids.
- Large files: simplify geometry and warn above ~200k entities.

## 3. Implementation

### Step 1: DXF parsing
```
Create engine/io/dxf_import.py using ezdxf: read entities, explode blocks for
display, convert units, return layers + simplified polylines. Tests with small
sample DXFs (include messy layers and blocks).
```

### Step 2: Import dialog
```
Import dialog: file pick, units, base point (click on drawing then click grid
intersection), rotation, layer checklist. Stored per storey in the project.
```

### Step 3: Underlay layer and snapping
```
Render underlay in the bottom Konva layer (grey, opacity slider, toggle U).
Add underlay snap points to the snapping service at lower priority.
Performance check with a real architectural DXF.
```

## 4. Dependencies
- Specs: 09
- Libraries: ezdxf

## 5. Scope limits
- **No automatic recognition** of columns or beams (v2)
- No DWG reading until D1 is decided
- No editing of the underlay geometry

## 6. Check when done
- [ ] A real architect's DXF imports, aligns to the grid and stays smooth
- [ ] Layers can be switched on and off
- [ ] Elements snap to underlay corners
- [ ] The underlay never appears in analysis, results or reports
- [ ] progress-tracker.md updated for unit 3.9
