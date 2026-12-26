# 29 – 3D Load Path Viewer

> Build units: 7.x · Depends on: 13 (3D view), 15 (load take-down), 18–22 (designs), 28 (ribbon) · Requested by the user 2026-12-26.

## 1. Goal
A separate window showing the building in 3D with its **load path**: arrows showing where load goes (slab → beam → column → foundation → soil) with the **value carried at each step**, the **bending moment (and shear) diagrams** drawn on the members, and the **deflected shape** of the beams. It explains the structure at a glance: for checking, teaching and client meetings.

## 2. Design

### 2.1 Window
- Opens from **Analysis → Results → "3D load path"** (and Design → Review). A second Electron window (can go on a second monitor), same engine session; closes with the project.
- Follows the main window: re-reads when results change; shows "OUT OF DATE – re-run" when any shown element is stale, and "Not analysed" when there are no results.
- Black-on-white/dark theme from the tokens; a print/snapshot button saves a PNG of the view.

### 2.2 What it shows (toggle each in a side panel)
- **Load arrows (the load path):**
  - Slabs → beams/walls: distributed arrows along each supporting edge with the line load (kN/m) or edge total (kN).
  - Beams → supports: a reaction arrow at each support with its value (kN).
  - Columns: an arrow down each storey segment with the axial load at its bottom (kN), growing storey by storey.
  - Foundations: base reaction arrow (kN) and the soil pressure under each footing (kN/m², shaded block or arrows).
  - Arrow size proportional to the value (legend shows the scale); colour by member type (tokens).
- **Load basis:** Gk · Qk · Gk+Qk (service) · ULS — one selector; every number and arrow follows it. Imposed-load reduction shown on column values when on.
- **Bending moment diagrams:** drawn on each beam in its vertical plane, sagging below / hogging above, with peak values labelled (kN·m). Shear force diagrams as an alternative toggle. Column end moments as small arcs/values at each storey (from the stored sub-frame results).
- **Deflected shape:** beams only, exaggerated by a stated factor (e.g. ×200), with the maximum value labelled (mm). Labelled clearly **"indicative elastic deflection (uncracked, service load) — the code check uses span/effective depth (cl. 3.4.6 / EC2 7.4.2)"**. Slabs, columns and footings are not deflected (the engine does not compute their deflections).
- **Trace one path:** click a column or footing → only its load path is shown (the slabs, beams and columns feeding it, highlighted, others faint), with its take-down totals in the side panel. Click a beam → its supports and reactions.
- **Storey stepping:** show storeys cumulatively from the roof down (slider), so the load can be watched building up to the foundation.

### 2.3 Rules
- **Every number comes from the engine's stored results** (reactions, take-down sections, moment/shear stations, footing pressures). The UI computes nothing but positions and arrow lengths for display.
- Deflection values come from a new engine output (below); nothing is estimated in the UI.
- Labels use the plan-label rules: zoom-dependent, hidden rather than overlapping; hover shows the full value.

## 3. Implementation (plan each step first; stop at 700 production lines per step)
- **29a – Engine data:** `GET /results/load-path` returns, per element, the arrows (origin, direction, value, basis, source → target ids) for each load basis, from the stored results; and beam service deflection stations from the existing continuous-beam analysis (stiffness method, Ec from the code layer, gross section I, SLS combination) stored with the analysis run. Tests: arrow values equal stored reactions/take-down; deflection of a simply supported test beam equals 5wL⁴/384EI.
- **29b – Window + arrows:** second Electron window (preload/token as the main window; closes with the project), R3F scene reusing spec 13's geometry, arrows and value labels, load-basis selector, legend, out-of-date banner.
- **29c – Diagrams and deflection:** BMD/SFD on beams, column end moments, deflected shape with factor and caveat.
- **29d – Trace and storey stepping:** click-to-trace, storey slider, PNG snapshot. Manual checklist.

## 4. Dependencies
Specs 13, 15, 18–22, 28. Wind (16) adds lateral arrows later.

## 5. Scope limits
- No slab, column or foundation deflections; no cracked-section deflection; no animation of time-dependent effects.
- Not a design tool: nothing can be edited in this window.
- No new analysis method: arrows show the stored analysis as it is (including its simplifications, which the panel states: simply supported/continuous beam reactions, sub-frame column moments).

## 6. Check when done
- [ ] Every arrow value equals a stored engine value (test), for each load basis.
- [ ] Column arrows grow storey by storey to the base reaction; footing pressure matches the stored check.
- [ ] BMD peaks equal the stored peaks; deflection test against 5wL⁴/384EI.
- [ ] Deflection caveat always visible when deflection is shown.
- [ ] Trace mode shows exactly the elements feeding the clicked member.
- [ ] Window follows result changes and shows OUT OF DATE; closes with the project.
- [ ] Usable at 1366 × 768 on a second window.
