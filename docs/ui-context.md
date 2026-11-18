# UI Context

## 1. Personality
A **serious engineering tool**: calm, dense with information but never cluttered, and trustworthy. Think precision instrument, not consumer app. One accent colour. No decoration that doesn't carry meaning.

## 2. Theme tokens

| Token | Light (default) | Dark |
|---|---|---|
| `bg` | #F7F8FA | #0F1316 |
| `surface` | #FFFFFF | #171C20 |
| `border` | #E2E5E9 | #2A3137 |
| `text` | #14181C | #E6E9EC |
| `text-muted` | #5C6670 | #9AA4AD |
| `accent` (teal) | #0B7373 | #2BB3B3 |
| `on-accent` | #FFFFFF | #0F1316 |
| `danger` | #B42318 | #F04438 |
| `selection` | #E2EFEF | #1B373A |

- `on-accent` is the text/icon colour on an `accent` fill. It must stay at **≥ 4.5:1** (WCAG AA) against `accent` in both themes, and a test enforces this. The light accent was darkened from #0F8C8C (4.08:1 with white) to #0B7373 (5.65:1).
- `selection` is the selected-row tint (model explorer): `text` and `text-muted` on it stay ≥ 4.5:1 and the `accent` bar ≥ 3:1 in both themes (contrast test).
- `danger` is for **destructive actions only** (delete, discard). It is not a status colour; failures use the status red below.

Status colours (meaning only; never decorative):

| Status | Colour | Use |
|---|---|---|
| Pass | green #1E9E5A | Element passes all checks |
| Fail | red #D23C3C | Any check fails |
| Out of date | amber #D99A1E | Inputs changed, needs re-run |
| Not designed | grey | No result yet |
| Override fail | red + hatch pattern | Engineer kept a failing choice |

Status is **never shown by colour alone**. Always pair it with an icon or label (✓ ✗ ⟳ –) for colour-blind users and for black-and-white printing.

**Typography:** Inter (UI) and JetBrains Mono (numbers, formulas, calc sheets). Tabular figures for all numbers.

## 3. Layout

```
┌────────────────────────────────────────────────────────────────────┐
│ Top bar: project name · code badge (BS 8110 / EC2) · storey picker │
│          · Validate · Analyse · Design · Re-run out-of-date · PDF  │
├──────┬──────────────────────────────────────────────┬──────────────┤
│ Side │                                              │ Calc panel   │
│ bar  │          Full-screen canvas                  │ (opens when  │
│(coll-│   plan view · grid · underlay · elements     │ an element   │
│apsi- │   coloured by status                         │ is clicked)  │
│ble)  │                                              │              │
│      │                                              │              │
├──────┴──────────────────────────────────────────────┴──────────────┤
│ Status bar: errors (n) · out of date (n) · fails (n) · autosaved ✓ │
└────────────────────────────────────────────────────────────────────┘
```

- **Sidebar** (collapsible, resizable like the calc panel: drag its right edge or focus the handle and use ← → (16 px), Home / End; 200-480 px, default 256 px, remembered in `ui.layout`; no handle when collapsed): Project, Grids and Storeys, Elements, Loads, Soils, Results, Drawings, Reports.
  - **Model explorer** (VS Code style; Elements opens or closes it; while it is open the section list and Quick Design fold into a compact row of icons at the top (tooltips, keyboard focusable, active section in the accent colour) and the explorer fills the remaining height; closing it restores the full list; hidden when the sidebar is collapsed). The engine builds the tree: root = project name → **Grids** → each grid (eye toggle: show or hide on the canvas) → X lines / Y lines → line labels; **Storeys** (top-down, current storey ●) → each storey → Columns / Beams / Slabs / Walls with counts → element ids; **Foundations** → ids. Rows: chevron (click = expand only), indent guides, type icon, label, grey detail and count; hover row; selected row = `selection` tint with normal text and a 2 px accent bar on the left; keyboard focus = 2 px accent outline inside the row; "Collapse all" in the header. Folder label click toggles it (VS Code). Click a grid: select, highlight on the canvas, zoom to it; double-click or Enter: open it in Grids & Storeys. Click a grid line: select and highlight only that line. Click a storey: make it current (same as the top-bar picker). Click an element: switch to its storey, then select it. Keyboard: ↑ ↓ Home End move, → expands or goes to the first child, ← collapses or goes to the parent, Space selects, Enter opens, V shows or hides the focused grid. The expanded nodes are saved with the project as a view setting that marks nothing out of date.
- **Canvas:** fills the screen. A view switch in the top-left corner toggles **2D Plan | 3D | Split**.
  - **2D Plan:** pan, zoom, snap to grid, intersections and underlay. All editing happens here.
  - **Snapping** (always on in v1; a toggle comes with the placement tools, spec 10): grid intersections (within a grid and between visible grids where both drawn lines meet; from the engine) > element endpoints > midpoints > grid lines, within 10 px on screen. A marker in the accent colour shows the snap, its shape names the kind (square intersection, circle endpoint, triangle midpoint, × on a line) and a label says it in words ("Intersection B/2"); the status bar shows the snapped coordinates and the label. No snapping while panning; hidden grids give no snaps.
  - **3D:** rotate (left-drag), pan (right-drag), zoom (wheel), view cube with Top/Front/Side/Iso presets, a storey visibility filter, and click to select. View-only in v1.
  - **Split:** plan and 3D side by side, with selection synced between them.
  - Both views colour elements by status.
- **Calc panel** (right, resizable, collapsible): shows the selected element's CalcSteps grouped by check (flexure, shear, deflection, detailing). Each step shows clause · formula · substituted values · result · ✓/✗. Failures sit at the top with suggested fixes as buttons that **open** the edit, never apply it silently.
- **Error list** (bottom drawer): validation errors. Click one to zoom to the problem.

## 4. Key screens
1. **Start:** new project, open recent, recover from backup
2. **Project setup:** code, materials, covers, exposure, units
3. **Model editor:** canvas plus sidebar plus properties
4. **Loads:** load type selection, area/line/point loads, wind parameters
5. **Soils:** soil profiles for foundations
6. **Results overview:** table of all elements with status, filterable
7. **Drawing editor:** generated member drawing with parametric controls (bars, spacing, labels, notes, title block, annotation drag)
8. **Report builder:** choose elements, generate calc sheets, BBS and drawings as PDF

## 5. Interaction rules
- Selecting an element anywhere (canvas, model tree, table, error list) selects it everywhere. There is one selection store; its keys name the kind and the id (`grid:G1`, `gridline:G1:B`, `storey:S1`, `element:B3`) because ids are unique only within a kind.
- Destructive actions (delete storey, change design code) need confirmation and are undoable.
- Changing the design code marks **all** results out of date.
- Overrides need a reason in a modal before they're saved, and show the hatch pattern afterwards.
- Undo/redo for every model edit (Ctrl+Z / Ctrl+Y).
- Keyboard shortcuts for the main tools (B beam, C column, S slab, W wall, Shift+F foundation, R rotate selected columns 90°, Tab cantilever length after a beam start, Esc cancel). F is zoom to fit (spec 09), so the foundation tool uses Shift+F (founder, 2026-11-18).
- A long analysis shows a progress bar and can be cancelled.

## 6. Print style
- Calc sheets: A4 portrait, monospace calculations, header with project, element, code, engineer, date and page X of Y.
- Drawings: A3/A4 landscape, title block, scale bar, black and white safe.
- Overrides print in red **and** with the label "✗ FAILS – check again (engineer override)".
- Footer disclaimer: results must be checked by a qualified engineer.
