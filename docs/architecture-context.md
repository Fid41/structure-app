# Architecture Context

> Read this before writing any code. It explains how the system fits together and why.

## 1. High-level shape

```
┌──────────────────────────── Electron desktop app ─────────────────────────────┐
│                                                                               │
│  React + TypeScript + Tailwind UI  (renderer process)                         │
│   ├─ Canvas (2D plan editor, underlay, selection)                             │
│   ├─ 3D viewer (three.js: orbit, select, status colours; view-only in v1)     │
│   ├─ Panels (properties, loads, calc side panel, error list)                  │
│   └─ Drawing editor (parametric member drawings)                              │
│              │  typed API client (JSON over localhost HTTP)                    │
│              ▼                                                                │
│  Python engine  (local sidecar process, FastAPI on 127.0.0.1, random port)   │
│   ├─ model/        geometry + elements + project state                        │
│   ├─ validation/   model checks → error list                                  │
│   ├─ loads/        load cases, wind, combinations (per code)                  │
│   ├─ analysis/     load takedown, continuous-beam solver                      │
│   ├─ codes/        BS8110/ , EC2/   ← swappable DesignCode implementations    │
│   ├─ design/       element designers (slab, beam, column, wall, foundation)   │
│   ├─ detailing/    bar selection, curtailment, bar bending schedule (BS 8666) │
│   ├─ drawings/     drawing scene generator (vector primitives)                │
│   ├─ reports/      calc sheet + BBS + drawing → PDF                           │
│   ├─ io/           project file, autosave, backups, DXF/DWG import            │
│   └─ calc_trace/   CalcStep records (single source for panel + PDF)           │
│                                                                               │
│  Local storage: one project file per job (SQLite) + backups folder            │
└───────────────────────────────────────────────────────────────────────────────┘
```

**Why this shape**
- **Python engine:** it is where the engineering lives. It is testable without any UI, and it matches the founder's existing skills.
- **Electron + React:** one UI codebase, and it can become the web version later. In v2 the engine moves behind a server; the UI barely changes.
- **Localhost API, not direct calls:** a clean boundary. The UI never does engineering maths.
- **Offline first:** no network calls in v1.

## 2. Core principles (do not break)

1. **The UI never calculates.** Every engineering number comes from the engine.
2. **One calc trace, three uses.** Design functions return `CalcStep` records. The side panel, the PDF calc sheet and the failure messages all render the same records, so they can never disagree.
3. **The code layer is swappable.** Designers call a `DesignCode` interface (load factors, material factors, flexure, shear, deflection, detailing rules). BS 8110 and EC2 are two implementations. No `if code == "BS8110"` scattered through the designers.
4. **Analysis is swappable.** The `AnalysisMethod` interface has one v1 implementation (`LoadTakedown`). Frame analysis plugs in during v2.
5. **No automatic resizing.** The engine may *suggest* fixes. Only the user changes the model.
6. **SI units internally:** N, mm, N/mm² (MPa). Conversion happens only at display and input.
7. **Drawings are derived.** A drawing is generated from the designed element plus user drawing edits. It can never show reinforcement the calc did not check.

## 3. Data model (simplified)

```
Project
 ├─ settings: code (BS8110|EC2), code settings → `CodeSettings` { edition: BS 8110 "1997 + Amd 3 (2007)" (default) | "1997 original"; EC2 National Annex "UK NA" (default) | "Recommended (CEN)" · combination_rule: EC2 only, "6.10" (default) | "6.10a/b" }, concrete grade, steel grade, covers, exposure, units, base_level_mm (level of the lowest storey, default 0)
 ├─ grids: [Grid { id, type: orthogonal|skewed, lines[] }]
 ├─ nodes: [Node { id, x_mm, y_mm }]   ← plan points that beams, columns and walls reference
 ├─ storeys: [Storey { id, name, level_mm, height_mm }]   ← lowest first; level_mm engine-computed: level[0] = base level, level[i+1] = level[i] + height[i]
 ├─ elements:
 │   ├─ Slab   { id, storey, boundary (beam/wall ids), type: one_way|two_way, thickness_mm }
 │   ├─ Beam   { id, storey, start_node, end_node, b_mm, h_mm, flange? }
 │   ├─ Column { id, node, storey_from, storey_to, b_mm, h_mm }
 │   ├─ Wall   { id, storey range, polyline, thickness_mm, is_core }
 │   └─ Foundation { id, type: pad|strip|combined, supports[], soil_ref }
 ├─ soils: [SoilProfile { id, bearing_capacity_kPa, unit_weight, ... }]
 ├─ loads: [LoadCase], user-selected load types, area/line/point loads
 ├─ results: per element → { analysis, design, calc_trace[], status, input_hash }
 ├─ overrides: [{ element_id, field, value, reason, user, timestamp }]
 ├─ drawing_edits: per drawing ("beam:B1+B2") → label and dimension moves, engineer notes, title fields
 └─ title_block: company, drawn by, checked by (one per project)
```

**Element status:** `not_designed | pass | fail | out_of_date | override_fail`

**Nodes:** a node is a plan point (`x_mm`, `y_mm`) shared by all storeys. Columns span storeys at a node; beams connect two nodes on one storey; walls run through nodes. Project validation rejects two nodes within 1 mm of each other (`NODE_MERGE_TOLERANCE_mm`).

### 3.1 2D and 3D views
- There is **one model**, shown two ways. The data is already 3D: plan geometry plus storey levels.
- The **2D plan** (Konva) is where all editing happens in v1.
- The **3D view** (three.js via react-three-fiber) builds extruded solids from the same model: beams, columns, slabs, walls, foundations. It supports orbit/rotate, pan, zoom, preset views (top, front, side, isometric), show or hide storeys, and click-to-select.
- Both views read the same UI store, so selecting in 3D opens the calc panel just as it does in 2D.
- The 3D geometry is built in the UI from model data. It is display only and is never used for engineering.
- Performance: use instanced meshes for repeated members so a 15-storey model rotates smoothly.

## 4. Dependency and "out of date" tracking

- The engine keeps a **dependency graph** (DAG): slab → supporting beams → columns → foundations. Walls receive wind and gravity loads.
- Each result stores an `input_hash` (the element's inputs plus upstream results).
- When the model changes, the engine recomputes the hashes. Any element whose hash changed becomes `out_of_date`. **Nothing is re-run automatically.**
- "Re-run" designs the out-of-date elements in dependency order.

## 5. Analysis (v1: load takedown)

1. **Slabs:** two-way panels use code coefficient tables (BS 8110 Table 3.14/3.15, or the EC2 equivalent method, **to be confirmed**). Loads go to the supporting beams by tributary area or yield-line distribution.
2. **Beams:** continuous-beam solver (stiffness method), including the code-required **pattern loading** arrangements. Outputs moment/shear envelopes and support reactions.
3. **Columns:** collect reactions storey by storey. Moments come from the code's simplified sub-frame or eccentricity rules, under the braced assumption.
4. **Walls/cores:** wind load to code (BS 6399-2 for BS 8110 projects, EN 1991-1-4 for EC2 projects). Each wall is designed as a vertical cantilever, with load shared by relative stiffness.
5. **Foundations:** column/wall reactions plus self-weight, checked against the soil profile.

Assumptions such as braced structure, simple supports and the chosen distribution method are recorded in the calc trace and printed.

## 6. Calc trace format

```python
CalcStep(
    id="beam.B12.flexure.span1.K",
    title="Section capacity factor K",
    clause="BS 8110-1:1997 cl. 3.4.4.4",
    formula="K = M / (b d² fcu)",
    substituted="K = 185.0e6 / (300 × 540² × 30)",
    value=0.0705,
    unit="-",
    check=Check(limit=0.156, comparator="<=", status="pass"),
)
```

Every designer returns `DesignResult { status, steps: [CalcStep], suggestions: [Suggestion], reinforcement }`.

## 7. Persistence

- **Project file:** a single SQLite file with the extension `.mtsd` (Metta Tech Structural Design, D5), a `schema_version` in its `meta` table and numbered migrations (`engine/io/migrations.py`). Records keep typed columns for ids and links plus a JSON `data` column, so a new model field is a data migration. Journal mode **DELETE** (no WAL): after every save the `.mtsd` file alone is complete and self-contained. The engine accepts only `.mtsd` paths; the UI passes only paths from the native Open/Save dialogs.
- **Autosave:** debounced, about 3 seconds after the last change, written atomically (write to a temp file, then rename).
- **Backups:** a rolling 10 snapshots in a `backups/` folder next to the project, hidden from the user. Restoring is available from a recovery dialog after a crash.
- **Crash recovery:** on start-up, if the last session did not close cleanly, offer to restore the newest snapshot.

## 8. DWG / DXF import

- **DXF:** read with `ezdxf` (open source).
- **DWG:** a proprietary format. Options: bundle the ODA File Converter (free, but check its licence terms for commercial redistribution) or LibreDWG (GPL, which affects licensing). **Decision is open.** Until it's settled, v1 accepts DXF and tells users to "Save As DXF" from AutoCAD.
- Imported geometry is an **underlay only**: shown on the canvas, snappable, never treated as structure.

## 9. Outputs

- **PDF generation:** in the Python engine (ReportLab or WeasyPrint; pick one in build unit 1.x and stick to it).
- **Calc sheet:** project header, element ID, code, assumptions, then the CalcSteps in order and a summary. Overrides print in red.
- **Bar bending schedule:** to BS 8666 shape codes, generated from the detailing results.
- **Drawings:** the engine produces a vector "drawing scene" (lines, arcs, text, dimensions, hatches). The UI renders it for editing; the PDF writer renders it for print. DXF export reuses the same scene in v1.1.

## 10. Packaging

- Electron Builder for the installer (Windows first).
- The Python engine is bundled with PyInstaller as a sidecar executable. Electron starts it on launch and shuts it down on exit.
- Communication is on `127.0.0.1` only, using a random port and a per-session token.

## 11. Open decisions

| # | Decision | Default until decided |
|---|---|---|
| D1 | DWG converter (ODA vs LibreDWG) | DXF only |
| D2 | PDF library | ReportLab |
| D3 | EC2 two-way slab method | Confirm with the reference text before unit 4.x |
| D4 | Canvas libraries | Konva (2D plan), three.js + react-three-fiber (3D view) |
| D5 | Project file extension and product name | Extension `.mtsd` decided (2026-11-16); product name TBD |
| D6 | Notional horizontal loads / imperfections treatment | Follow each code; verify in the design units |
