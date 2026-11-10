# 09 – Editor: Grids, Storeys and 2D Canvas

> Build units: 3.4–3.5 · Depends on: 01, 08

## 1. Goal
Give the user a fast, precise 2D plan editor: grids, storeys, pan, zoom and snapping. Everything else in the model is placed on this.

## 2. Design
- **Grids:** orthogonal (X and Y lines with labels A, B, C… / 1, 2, 3…) and skewed (a line set at an angle). Input by table: label + spacing (m) or absolute offset. Curved grids are out of scope.
- **Storeys:** table of name, level (m) and height (m). Storey picker in the top bar.
- **Canvas** (Konva):
  - Pan (middle-drag or space+drag), zoom to cursor (wheel), zoom to fit (F)
  - Grid lines with bubbles and labels
  - **Snapping:** grid intersections (priority), grid lines, element endpoints and midpoints, with a visible snap marker
  - Cursor coordinates in the status bar (m)
  - Layers: underlay (spec 11) · grids · elements · selection · annotations
  - Must stay smooth (≥ 50 fps pan) with 500+ elements on a storey
- The model lives in the engine. The UI keeps a synced copy for rendering. Edits are sent as commands (see spec 10).

## 3. Implementation

### Step 1: Grid and storey model + API (unit 3.4)
```
Add Grid (orthogonal|skewed) and Storey models in engine/model with validation
(unique labels, positive spacing, ascending levels). CRUD endpoints. Tests.
```

### Step 2: Grid and storey editors
```
Build table editors in Sidebar → Grids & Storeys (add/remove/reorder rows,
spacing in m). Storey picker in the TopBar.
```

### Step 3: Canvas core (unit 3.5)
```
Build /ui/src/features/canvas with Konva: layers per spec 09 §2, pan, zoom to
cursor, zoom to fit, grid rendering with bubbles, cursor coordinates.
World units mm; screen transform in one place.
```

### Step 4: Snapping
```
Implement a snapping service (grid intersections > endpoints > midpoints >
grid lines) with tolerance in screen pixels and a snap marker. Unit-test the
snapping maths. Performance test: render 500 dummy beams and confirm smooth pan.
```

## 4. Dependencies
- Specs: 01, 08
- Libraries: konva, react-konva

## 5. Scope limits
- No element placement (spec 10)
- No curved grids
- No 3D (spec 13)

## 6. Check when done
- [ ] Orthogonal and skewed grids display correctly with labels
- [ ] Storeys can be added and reordered, and the picker switches storeys
- [ ] Snapping to intersections is reliable and visible
- [ ] Pan and zoom stay smooth with 500 elements
- [ ] Grids and storeys save and reload (spec 08)
- [ ] progress-tracker.md updated for units 3.4–3.5
