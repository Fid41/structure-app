# 13 – 3D View

> Build units: 3.12–3.13 · Depends on: 10, 12

## 1. Goal
Let users rotate and inspect the whole building in 3D, select elements and see their design status. It's the same model as the 2D plan, and **view-only** in v1.

## 2. Design
- three.js via react-three-fiber. Geometry is built in the UI from model data (display only).
- Solids: columns (box), beams (box under slab level), slabs (extruded polygon), walls (extruded polyline), foundations (box at founding level).
- Controls: rotate (left-drag), pan (right-drag), zoom (wheel), a **view cube** with Top/Front/Side/Iso presets, and zoom to fit.
- Storey visibility filter (show all, a range, or one storey). Element-type toggles.
- Colour by status (pass/fail/out of date/not designed/override) or by element type. A legend is always visible.
- Hover highlight. Click selects (syncs with spec 12's store and opens the calc panel).
- View switch in the canvas corner: **2D Plan | 3D | Split**.
- Performance: instanced meshes per element type. Target ≥ 40 fps on a 15-storey, ~2,000-element model on a mid-range laptop.

## 3. Implementation

### Step 1: Scene from model (unit 3.12)
```
Create /ui/src/features/view3d: build meshes from the model (spec 13 §2) with
instancing, lights, ground grid, orbit controls, view cube with presets, zoom to fit.
Unit-test the geometry builder (e.g. column height = storey height).
```

### Step 2: Selection and status colours (unit 3.13)
```
Raycast picking → shared selection store → calc panel opens. Hover highlight.
Colour modes (status / type) with legend. Storey and type filters.
```

### Step 3: Split view and performance
```
Add the 2D | 3D | Split switch; selection synced both ways.
Performance test with a generated 15-storey, 2,000-element model; record fps.
```

## 4. Dependencies
- Specs: 10, 12
- Libraries: three, @react-three/fiber, @react-three/drei

## 5. Scope limits
- **No editing in 3D** (v2)
- No rendering of reinforcement in 3D (later)
- No engineering calculations from 3D geometry

## 6. Check when done
- [ ] The building matches the 2D model on every storey
- [ ] Rotate, pan, zoom and presets work smoothly at 15 storeys
- [ ] Clicking in 3D opens the right calc panel
- [ ] Status colours and legend are correct
- [ ] Split view keeps selection in sync
- [ ] progress-tracker.md updated for units 3.12–3.13
