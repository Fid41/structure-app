# 10 – Editor: Placing Elements

> Build units: 3.6–3.8 · Depends on: 09

## 1. Goal
Users build the structure on the plan: columns, beams, slabs, walls/cores and foundations, plus soil profiles. Every edit can be undone.

## 2. Design
- **Tools** (with keyboard shortcuts): Select (Esc) · Column (C) · Beam (B) · Slab (S) · Wall (W) · Foundation (Shift+F; F stays zoom to fit, founder 2026-11-18) · Rotate selected columns 90° (R)
- **Column:** click a node to place it. Default size from project settings. It spans the current storey; "copy to storeys" lets the user repeat it.
- **Beam:** click start node, then end node. Chain mode continues from the last end.
- **Slab:** click inside a closed region bounded by beams/walls; the panel is detected automatically. Type: one-way / two-way (auto-suggested from aspect ratio, user can change). Thickness.
- **Wall/core:** polyline drawing, thickness, "is core" flag. Spans selected storeys.
- **Foundation:** select columns or walls, then choose pad / strip / combined. Link to a soil profile.
- **Soils page:** soil profiles with name, allowable bearing pressure (kPa) or soil parameters, unit weight and founding depth.
- **Properties panel:** edits the selected element(s), with multi-select edit for shared fields.
- **Commands:** every edit is a command (`AddBeam`, `MoveColumn`, `SetProperty`…) sent to the engine. The undo/redo stack lives in the engine so the model stays consistent.
- **Copy storey:** duplicate the whole storey layout to other storeys.

## 3. Implementation

### Step 1: Element models and command system
```
Add Column, Beam, Slab, Wall, Foundation, SoilProfile models in engine/model.
Implement a command pattern with undo/redo in the engine; endpoints
POST /commands, POST /undo, POST /redo. Tests for each command and undo.
```

### Step 2: Columns and beams (unit 3.6)
```
Add Column and Beam tools on the canvas using snapping, chain mode for beams,
properties panel editing, Ctrl+Z / Ctrl+Y, delete. Render beams as lines with
width, columns as filled rectangles, labelled (C1, B1…).
```

### Step 3: Slabs and walls (unit 3.7)
```
Implement slab panel detection (closed loops of beams/walls on a storey) in the
engine with tests (rectangular, L-shaped bays, skewed). Slab tool picks a region.
Wall tool draws polylines with thickness and core flag across storeys.
```

### Step 4: Foundations and soils (unit 3.8)
```
Soils page (table + form). Foundation tool: select supports → choose type → link
soil profile. Render footprints on the lowest storey.
```

### Step 5: Copy storey
```
Add "Copy storey to…" (choose target storeys), as a single undoable command.
```

## 4. Dependencies
- Specs: 09

## 5. Scope limits
- No design or analysis here
- No editing in 3D (v2)
- No stairs, retaining walls, flat slabs, rafts or piles (v1.1+)

## 6. Check when done
- [ ] A 4-storey building can be fully modelled in under 15 minutes
- [ ] Slab panels are detected correctly for rectangular, L-shaped and skewed bays
- [ ] Every action undoes and redoes correctly
- [ ] Multi-select edit works
- [ ] Everything saves and reloads
- [ ] progress-tracker.md updated for units 3.6–3.8
