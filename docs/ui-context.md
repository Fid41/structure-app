# UI Context

## 1. Personality
A **serious engineering tool**: calm, dense with information but never cluttered, and trustworthy. Think precision instrument, not consumer app. One accent colour. No decoration that doesn't carry meaning.

## 2. Theme tokens

The Figma variables of `docs/design/figma-extract.md` (spec 28), light and dark values exactly as there, in `ui/src/index.css` (the only place hex colours may appear). CSS name `--token-<figma name with "/" as "-">` (bg/canvas → `--token-bg-canvas`, class `bg-bg-canvas`): `bg/canvas|surface|subtle|sidebar|sidebar-active`, `border/default|strong`, `text/primary|secondary|inverse|sidebar`, `brand/primary|primary-soft`, `accent/rebar`, `status/ok|fail|warn` (+ `-soft`), `member/beam|column|slab|wall`.

- Roles: `on-fail` = `text/inverse` (text on a solid destructive fill: white is 3.3:1 on the dark fail red), `member/foundation` = `accent/rebar` (footings in the 3D type colouring), "not designed" = `text/secondary`.
- The old names (`bg`, `surface`, `border`, `text`, `text-muted`, `accent`, `on-accent`, `danger`, `selection`, `status-pass`, `status-out-of-date`, `type-*`) are **deprecated aliases** of the Figma tokens; new work uses the Figma names and old screens move over gradually.
- **Coloured text always uses a text variant** (founder): `status/ok-text`, `status/warn-text`, `status/fail-text`, `brand/text` (light #2c764d, #846315, #bc382a, #0d737d; dark #4bbd84, #d7a93f, #e37b70, #2aa9b4: the smallest shift of the base colour reaching 4.6:1 on canvas, surface, subtle, its soft fill and the selection tint). This covers status bar counts, ✓/⚠/✗ labels, badges and pills even with a glyph, and texts on the plan. Base status and brand colours are for fills, icons, outlines and marks only.
- **Model explorer** sits on the Figma dark sidebar in both themes (`bg/sidebar`, `bg/sidebar-active`, `text/sidebar`; row labels in the dark-theme primary text #e6e9ec, marks, selection bar and focus ring in the dark-theme brand #2aa9b4). The `data-sidebar` scope maps the generic roles to these, so components inside it need no colours of their own.
- Destructive buttons: outline in `status/fail-text`; the solid (hover) fill is `status/fail` with `on-fail` text. Text on soft status backgrounds uses `text/primary`.
- A test (`ui/src/theme/contrast.test.ts`) keeps every text token ≥ 4.5:1 on canvas, surface and subtle, sidebar text on the sidebar, primary text on the soft status and selection backgrounds, inverse text on brand and fail fills, in both themes.
- "Not designed" grey equals the footings' rebar grey, so in the 3D status colouring undesigned members have dashed edges (and a dashed legend swatch).
- The drawing sheet stays black on white in both themes (`sheet-paper`, `sheet-ink`).

Status colours (meaning only; never decorative):

| Status | Colour | Use |
|---|---|---|
| Pass | `status/ok` green | Element passes all checks |
| Fail | `status/fail` red | Any check fails |
| Out of date | `status/warn` amber | Inputs changed, needs re-run |
| Not designed | `text/secondary` grey | No result yet |
| Override fail | red + hatch pattern | Engineer kept a failing choice |

Status is **never shown by colour alone**. Always pair it with an icon or label (✓ ✗ ⟳ –) for colour-blind users and for black-and-white printing.

**Typography** (spec 28): IBM Plex Sans (UI) and IBM Plex Mono (numbers, formulas), bundled with their OFL licences; type styles as Tailwind sizes `text-display` 28/36, `text-title` 20/28, `text-heading` 16/24, `text-body` 14/20, `text-small` 12/16, `text-label` 11/16, `text-mono` 13/20, `text-metric` 24/32. The drawing sheet, PDFs and DXF keep the engine's fonts (Inter for drawings). Tabular figures for all numbers.

## 3. Layout

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Title bar (drag): ▣ project name · code badge · undo/redo · ◐   [– ▢ ✕] │
├────────────────────────────────────────────────────────────────────────────┤
│ File│Home│Grid & Storeys│Columns│Beams│Slabs│Walls│Foundations│Loads│Analysis│…   │
│       │ (tabs only: text, no icons, no More menu; arrows below 1366 px)    │
│       · Re-run out-of-date · PDF                                           │
├────────────────────────────────────────────────────────────────────────────┤
│ Ribbon: [⬚ Select] [□ ╱ ▦ ▤ ▭ Structure] [▫ Foundations] [⟳ 🗑 Modify] … [˄]│
├──────────┬───────────────────────────────────────────────┬─────────────────┤
│ MODEL  ⇊ │                                               │ Properties |    │
│ building │        Main area: the active tab's page       │ Calculations    │
│ ▸ Grids  │   (Elements = full-screen canvas: plan view · │ (opens when an  │
│ ▸ Storeys│    grid · underlay · elements by status)      │ element is      │
│ ▸ Found- │                                               │ clicked)        │
│   ations │                                               │                 │
├──────────┴───────────────────────────────────────────────┴─────────────────┤
│ Status bar: ✗ errors · ⚠ warnings (model check) · messages · fails · saved │
└────────────────────────────────────────────────────────────────────────────┘
```

- **Title bar** (unit 3.5g-1, founder 2026-11-20): on Windows and Linux there is no native title bar or File/Edit/View/Window menu. The top bar is the window's drag region (its buttons stay clickable) and shows the app mark, project name, code badge, undo/redo, the Settings gear and the theme toggle; the native minimise / maximise / close buttons (with Windows snap layouts) are drawn over its right end by the title bar overlay, whose colours follow the theme (`surface` / `text` tokens). macOS keeps its native title bar and menu. Development builds keep Ctrl+Shift+I (devtools) and Ctrl+R (reload).
- **File tab** (spec 28; was the File button of unit 3.5g-1): the first ribbon tab, filled in the brand colour. Its ribbon: Project (New project… Ctrl+N · Open… Ctrl+O · Save Ctrl+S · Save As… Ctrl+Shift+S · Recover… · Close project · Recent projects ▾) | Exchange (Underlay…, with a project · Calc sheet PDF) | Setup (Project settings, with a project · Settings… Ctrl+,) | Exit (desktop app). Shown on the Start screen (the only tab that works without a project). Opening, creating or recovering another project closes the open one first (it is saved); a cancelled dialog keeps it open. Save As continues in the new file (lock, autosave and backups move there; the old file stays as last saved; the new path tops Recent). The shortcuts are handled by the renderer (no menu accelerators); Ctrl+N and Ctrl+O wait while a text field has focus, Ctrl+S works anywhere; copy, paste and select all stay with the text fields.
- **Settings window** (unit 3.5g-3, like Revit's File → Options): File → Settings…, Ctrl+, , the gear in the title bar or Project → Settings… in the ribbon. *This computer* (saved in the app settings file in Electron's userData, not in any project; read at start-up so the theme never flashes): Theme (Light / Dark / Follow Windows theme; the title bar toggle changes the same setting), length unit for new projects (mm / m), design code and its edition or National Annex for new projects, show the Start screen on launch (off: the last project reopens). *This project* (only while one is open; saved in the project through the engine, autosaved, undoable with Ctrl+Z): length unit (display and entry only; stored mm never change), design code (with the "Change design code?" warning), edition / National Annex / load combination. Autosave is always on and is not a setting.
- **Tab bar** (spec 28, Figma 21d; replaces the page tabs of unit 3.5f): the 13 ribbon tabs File, Home, Grid & Storeys, Columns, Beams, Slabs, Walls, Foundations, Loads, Analysis, Design, Detailing, Reports, always all shown (founder: no "More" menu anywhere): text only, tight padding, File filled in the brand colour; they fit from 1366 px, and below that the row scrolls with left/right arrow buttons. Nothing else sits in the row: Quick Design: Beam is in Home | Start from, the storey picker on the plan beside 2D / 3D / Split, Validate and Analyse in Analysis | Run, Design and Re-run out-of-date in Design | Run (Re-run also in Analysis | Run), the calc sheet PDF in Reports | Export and File | Exchange. A tab chooses the ribbon; Home, the member tabs and Loads also show the plan (Loads with its load overlay); the others keep the page (Quick Design included) and their commands open pages. **Contextual tab:** a member the user selects on the plan, in 3D or in the explorer shows its tab (Columns, Beams, Slabs, Walls, Foundations), only when the current tab is Home or a member tab, never while a text field has focus. The active tab is underlined in the brand colour. **Ctrl+1…Ctrl+9 still open the nine pages** (Project setup, Grids, Storeys, plan, Loads, Soils, Results, Drawings, Reports) and select the ribbon tab that owns each (File, Grid & Storeys ×2, Home, Loads, Foundations, Analysis, Detailing, Reports). Without an open project only File and Home (Start from) work (the others say "Open a project first"). Double-click a tab to minimise or restore the ribbon.
- **Ribbon** (unit 3.5g-2, regrouped by spec 28; Revit/AutoCAD style): under the tab row, the chosen tab's commands in labelled groups: large icon with the label under it, group name below, dividers between groups; tooltip = name + shortcut + why it is unavailable. Each tab's ribbon is a toolbar named after it ("Beams tools"). Unbuilt tools are not shown at all. Groups:
  - Home: Import (Underlay…) | Underlay (only when the shown storey has one: Show U · Snap (hold Alt to suspend) · opacity slider · Layers ▾) | Grid & storeys (Storeys page · Grid lines page) | View (2D · 3D · Split · Zoom to fit F · Show sizes) | Start from (Quick Design: Beam; without a project Home holds only this).
  - Grid & Storeys: Storeys (Storey table · Add storey · Base level · Copy storey…) | Grid (Grid lines · Orthogonal grid · Skewed grid · Add line · Bays · Show/hide grid V for the grid selected in the explorer). Add storey, Base level, Add line and Bays open their page with the field focused.
  - Columns: Create (Select Esc · Column C) | Edit (Rotate 90° R · Delete Del · Copy storey…) | Design (Design) | Output (Columns table · Member drawings · Bar bending schedule). Beams: Create (Select · Beam B · Chain beams · Cantilever: Tab after the start) | Supports & loads (Line load… · Point load…) | Edit (Delete · Copy storey…) | Design | Output (Beams table …). Slabs: Create (Select · Slab S · Cantilever slab) | Edit | Design | Output (Slabs table …). Walls: Create (Select · Wall W) | Edit (walls are not designed yet). Foundations: Create (Select · Foundation Shift+F) | Soil (Soil profiles page · Add soil profile) | Design | Output (Foundations table …). The wall and foundation tool options appear after Create while that tool is active (never folded). Picking a tool by key or button shows its member tab, only from Home or a member tab.
  - Loads: Cases (Load types… · Library…) | Assign (Area · Line · Point load…) | Show loads (All · Dead · SDL · Imposed · Roof imposed; never folded) | Check (Combinations · Column loads). Analysis: Run (Validate · Analyse · Re-run out-of-date) | Results (Column loads). Design: Run (Design · Re-run out-of-date) | Settings (Project settings) | Review (Beams, Slabs, Columns, Foundations tables). Detailing: Details (Member drawings) | Sheets (Print drawings… · Export DXF… of the open drawing) | Bars (Bar bending schedule). Reports: Report (Bar bending schedule) | Export (Calc sheet PDF, live while a quick beam result is shown · Drawings PDF…). The print dialog (unit 6.5c-2) lists every drawing by kind, each checked by the engine on the chosen paper (A3 / A4, kept for the session): a drawing it cannot print is disabled with the print's own reason; clashing labels are warned (red on screen only); default ticks are the open drawing from Detailing, every printable drawing from Reports; the PDF is saved as "<project> – drawings – <date>.pdf" (the drawing's title when only one); "Export DXF (ZIP)…" saves one DXF per ticked drawing (model space at 1:1 in mm, six S- layers) in "<project> – drawings – <date>.zip". The Drawing tab's title block has a Status select (PRELIMINARY / FOR APPROVAL / FOR CONSTRUCTION; an out-of-date drawing never prints FOR CONSTRUCTION).
  - Hidden while minimised (double-click a tab or the ˄ button; remembered in `ui.layout`); shown in Quick Design (a tab there changes only the ribbon); the File ribbon shows on the Start screen. Commands never fold into a list: while too narrow, groups from the right switch to small icons (tooltip names the command); if even that is too wide (below 1366 px) the row scrolls sideways.
- **Sidebar** = the model explorer only (collapsible to a thin rail with Ctrl+B, resizable like the calc panel: drag its right edge or focus the handle and use ← → (16 px), Home / End; 200-480 px, default 256 px, remembered in `ui.layout`; no handle when collapsed). "No project open" while none is open.
  - **Model explorer** (VS Code style; header "MODEL" with Collapse all and the sidebar collapse button). The engine builds the tree: root = project name → **Grids** → each grid (eye toggle: show or hide on the canvas) → X lines / Y lines → line labels; **Storeys** (top-down, current storey ●) → each storey with its level → Columns / Beams / Slabs / Walls with counts → element ids, then its underlay (file name · opacity, eye toggle; click: make the storey current, double-click / Enter: open the Underlay dialog); **Foundations** (count of foundations) → **Soil profiles** → soil ids ("Laterite · 150.0 kPa"), **Pads** / **Strips** / **Combined** with counts → foundation ids (supports · soil). Rows: chevron (click = expand only), indent guides, type icon, label, grey detail and count; hover row; selected row = `selection` tint with normal text and a 2 px accent bar on the left; keyboard focus = 2 px accent outline inside the row; "Collapse all" in the header. Folder label click toggles it (VS Code). Click a grid: select, highlight on the canvas, zoom to it; double-click or Enter: open it in the Grids tab. Click a grid line: select and highlight only that line. Click a storey: make it current (same as the storey picker). Click an element: switch to its storey (foundations have none), then select it (Properties opens). Click a soil: select it (`soil:SP1`) and open the Soils tab with its row highlighted. Keyboard: ↑ ↓ Home End move, → expands or goes to the first child, ← collapses or goes to the parent, Space selects, Enter opens, V shows or hides the focused grid. The expanded nodes are saved with the project as a view setting that marks nothing out of date.
- **Canvas:** fills the screen. A view switch in the top-left corner toggles **2D Plan | 3D | Split**.
  - **2D Plan:** pan, zoom, snap to grid, intersections and underlay. All editing happens here.
  - **Plan labels** (founder, 2026-12-24): one line each, placed by priority: selected → design fail (✗) → model-check errors → warnings (⚠) → columns → beams/walls → slabs → footings. A label is never drawn on another label, across a column, beam or wall, or inside one: a lower-priority label that has no room is shortened (name + status glyph, then name) or hidden. A label shows in full only when it fits its room (beams and walls their length on screen, slabs their width). Column names try above, the four corners, then below; the column size shows from 40 px wide or when selected, beside the name away from the column. The selected element always shows its full label. Hovering an element whose label is shortened or hidden shows its full text beside the cursor.
  - **Snapping** (always on in v1; a toggle comes with the placement tools, spec 10): grid intersections (within a grid and between visible grids where both drawn lines meet; from the engine) > element endpoints > midpoints > underlay vertices and centres of small closed shapes (spec 11; a centre wins while the cursor is inside its shape; shown layers only; ribbon toggle, Alt suspends) > grid lines, within 10 px on screen. A marker in the accent colour shows the snap, its shape names the kind (square intersection, circle endpoint, triangle midpoint, diamond underlay vertex, circle with a cross underlay centre, × on a line) and a label says it in words ("Intersection B/2"); the status bar shows the snapped coordinates and the label. No snapping while panning; hidden grids give no snaps.
  - **3D:** rotate (left-drag), pan (right-drag), zoom (wheel), view cube with Top/Front/Side/Iso presets, a storey visibility filter, and click to select. View-only in v1.
  - **Split:** plan and 3D side by side, with selection synced between them.
  - Both views colour elements by status.
- **Calc panel** (right, resizable, collapsible): shows the selected element's CalcSteps grouped by check (flexure, shear, deflection, detailing). Each step shows clause · formula · substituted values · result · ✓/✗. Failures (and design warnings) sit at the top with suggested fixes as buttons: a size, bars or link-legs fix applies **one undoable edit** on a click and the element goes out of date until re-run; a concrete grade fix opens Settings at the grade field (it changes every element). Nothing is applied without a click (founder, spec 18 step 2).
- **Problems drawer** (bottom; spec 12 step 2): tabs **Model check (n)** (the engine's validation issues grouped Errors / Warnings, ✗/⚠ with the word, message, suggested fix, elements · storey; click or Enter: Elements tab, the issue's storey, select its elements, zoom to the engine's box; rows naming a selected element are tinted; "⟳ out of date" after a model edit until Validate) and **Messages (n)** (the app's errors, never pop-ups). On the plan, elements of the shown storey's issues get a red (error) or amber (warning) outline and a ✗/⚠ badge by the label; a selected element keeps the accent outline. Analyse is disabled while the check has errors, is out of date or has not run (tooltip says which).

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
- Selecting an element anywhere (canvas, model tree, table, error list) selects it everywhere. There is one selection store; its keys name the kind and the id (`grid:G1`, `gridline:G1:B`, `storey:S1`, `element:B3`, `soil:SP1`) because ids are unique only within a kind.
- Destructive actions (delete storey, change design code) need confirmation and are undoable.
- Changing the design code marks **all** results out of date.
- Overrides need a reason in a modal before they're saved, and show the hatch pattern afterwards.
- Undo/redo for every model edit (Ctrl+Z / Ctrl+Y).
- Keyboard shortcuts for the main tools (B beam, C column, S slab, W wall, Shift+F foundation, R rotate selected columns 90°, Tab cantilever length after a beam start, U show or hide the storey's underlay, Esc cancel). F is zoom to fit (spec 09), so the foundation tool uses Shift+F (founder, 2026-11-18).
- A long analysis shows a progress bar and can be cancelled.

## 6. Print style
- Calc sheets: A4 portrait, monospace calculations, header with project, element, code, engineer, date and page X of Y.
- Drawings: A3/A4 landscape, title block, scale bar, black and white safe.
- Overrides print in red **and** with the label "✗ FAILS – check again (engineer override)".
- Footer disclaimer: results must be checked by a qualified engineer.
