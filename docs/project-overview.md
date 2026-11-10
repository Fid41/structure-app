# Project Overview

> Working name: **TBD** (structural design software by Metta Tech)
> Status: Planning complete, pre-build
> Last updated: 2026-11-09

## 1. What this is

A **desktop application for reinforced concrete building design**. Engineers model a building of up to 15 storeys. The app takes the loads down from slab to beam to column to foundation and designs every element to **BS 8110 or Eurocode 2** (the user chooses). It then produces three outputs: **approval-ready calc sheets**, **bar bending schedules** and **member drawings**.

The core promise: **every number is traceable.** Each result shows its code clause, its formula, the values substituted into it and the outcome, exactly as a hand calculation would. That is what earns a firm's trust, and it also teaches anyone who reads it.

## 2. Primary user

**Paying structural engineers and design firms (Nigeria first).**

They need to:
- Produce designs that can be submitted for approval and signed off
- Check any result by hand
- Work offline, because power and internet are unreliable

Secondary users (served by the same transparency, with no separate features in v1): the founder and colleagues, graduate engineers and learners.

## 3. Core flow

1. **Create project:** choose the design code (BS 8110 / EC2), materials, cover and units
2. **Define geometry** in one of three ways that all feed the same model:
   - Typed grids, spans and storey heights
   - Drawing on the canvas
   - Tracing over an imported DWG/DXF used as an underlay
3. **Place elements:** slabs, beams, columns, shear walls/cores, foundations
4. **Define loads:** the user selects the load types (dead, imposed, wind, finishes/partitions, line and point loads) and the code combinations are generated automatically
5. **Validate model:** analysis is **blocked** until the model is valid. The user gets a clickable error list that zooms to each problem.
6. **Analyse:** load takedown, slab to beam to column to foundation. Wind goes to shear walls and cores.
7. **Design:** each element is designed separately. The user clicks any element to see its full calc in the side panel.
8. **Review:** failures are shown in red with the reason, the clause and a **suggested fix**. Sizes are never changed automatically.
9. **Output:** calc sheets (PDF), bar bending schedule (PDF) and member drawings (PDF). Drawings are edited **parametrically inside the app**.

## 4. Agreed rules (from the interview)

| Area | Decision |
|---|---|
| Design codes | BS 8110 and EC2, user-selectable, behind a swappable code layer |
| Material | Reinforced concrete only |
| Height | Up to 15 storeys |
| Grids | Orthogonal and skewed (curved grids later) |
| Analysis (v1) | Load takedown: tributary or yield-line slab loads, continuous-beam analysis, reactions carried down |
| Lateral loads | Structure is assumed **braced**. Wind is calculated to code and resisted by shear walls/cores designed as cantilevers. Columns are designed as braced. The app warns if a tall building has no walls or cores. |
| Failed element | Flagged red with reason, clause and suggested fix. Never resized automatically. |
| Upstream change | Downstream elements are marked **out of date**. The user re-runs; nothing redesigns automatically. |
| Invalid model | Analysis is blocked until fixed |
| Engineer override | Allowed, with a mandatory reason. Printed in red as **"✗ FAILS – check again (engineer override)"**. |
| Saving | Autosave every few seconds, plus a hidden rolling backup of the last 10 snapshots |
| Drawings | Generated from the design and edited parametrically (bars, spacing, labels, notes, title block, annotation positions). No freehand CAD. |
| DWG | Trace-over underlay in v1. Automatic recognition is a later feature. |
| Platform | Desktop (Electron), fully offline |
| Views | 2D plan view for editing. 3D view to rotate and inspect the building, select elements and see status colours. Both show the same model. |
| Learning | No separate learn mode in v1. Transparent calcs serve learners. |

## 5. Scope

### v1.0 (must ship)
- Slabs: one-way and two-way (solid)
- Beams: continuous, rectangular and flanged (T/L)
- Columns: braced, axial plus uniaxial and biaxial bending
- Shear walls and cores: wind cantilever design
- 2D plan view for modelling and editing, plus a 3D view of the whole building (rotate, pan, zoom, select, colour by status)
- Foundations: pad, strip, combined, with a soil properties input page
- Load takedown and wind loading
- Calc sheets, bar bending schedule and member drawings (PDF)
- Both design codes

### v1.1+ (phased after v1.0)
- Staircases, retaining walls
- Flat slabs, raft foundations, pile foundations
- DXF/DWG **export** of drawings
- Curved grids

### v2
- 2D frame analysis (method B) and unbraced/sway design
- Editing elements directly in the 3D view
- AI assistant (needs internet and has a per-user API cost)
- Licensing: activation keys and trial period, added once the engine is proven
- Web version
- Automatic DWG element recognition

### Explicitly out of scope
- Steel, timber, masonry and precast
- 3D finite element analysis (ETABS/ProtaStructure class)
- Seismic design (Nigeria has low seismicity; reconsider for export markets)
- Freehand CAD editing

## 6. Definition of done for v1.0

> A real 4-storey RC building is designed end to end in the app, to **both** BS 8110 and EC2, and every element's results match independent hand calculations **within 2%**. The printed calc sheets, bar bending schedule and drawings are good enough to submit for approval.

## 7. Key risks

| Risk | Mitigation |
|---|---|
| Wrong engineering result | Every calc function is tested against published worked examples. 2% tolerance. Clause references are mandatory. |
| Scope creep | Strict phasing. Anything not in v1.0 goes on a "later" list. |
| Reading DWG files (proprietary format) | Support DXF natively. DWG goes through a converter; licence to be confirmed (see architecture doc). |
| Solo developer building through AI prompts | Small numbered build units, written rules for the AI, tests on every engineering function |
| Liability | Engineer stays responsible: no auto-resizing, overrides are logged and printed, disclaimer on outputs |
