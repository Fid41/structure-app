# Build Plan (v1.0)

Each unit is small enough for one focused AI coding session. Do them **in order**. A unit is finished only when its "done when" condition is true and all tests pass.

Strategy: first a **walking skeleton** (everything connected, nothing clever). Then **one element end to end** (a beam: calc, panel, PDF) to prove the design. Then widen out to the whole building.

---

## Phase 0: Skeleton

**0.1 Repository and tooling**
Done when: the repo has `/app`, `/ui`, `/engine` and `/docs`; `ruff`, `mypy --strict`, `pytest`, `eslint` and `vitest` each run with zero errors on an empty project.

**0.2 Python engine starts**
Done when: running the engine starts FastAPI on 127.0.0.1 with a random port and token, and `GET /api/v1/health` returns `{"status":"ok","version":...}` in a test.

**0.3 Electron shell launches the engine**
Done when: opening the app starts the engine sidecar, shows "Engine connected" in the UI, and closing the app stops the engine process (no orphan process left).

**0.4 Typed API client**
Done when: the TS client is generated from the engine's OpenAPI schema, and the UI calls `/health` through it with no hand-written types.

**0.5 UI shell and theme**
Done when: the top bar, collapsible sidebar, full-screen canvas area, collapsible right panel and status bar render. The light/dark toggle works using the tokens from `ui-context.md`.

---

## Phase 1: Calc trace and code layer

**1.1 CalcStep and DesignResult types**
Done when: `CalcStep`, `Check`, `Suggestion` and `DesignResult` exist with tests, and serialise to JSON through the API.

**1.2 DesignCode interface**
Done when: an abstract `DesignCode` defines load factors, material factors and check methods. A fake test implementation passes the interface contract tests.

**1.3 BS 8110 material and load factors**
Done when: the BS 8110 module returns γf combinations and γm values with clause references, and the tests match the code tables.

**1.4 EC2 material and load factors**
Done when: the same as 1.3 for EC2 / EN 1990 (including the 6.10 or 6.10a/b choice, with the default documented), and the tests match.

**1.5 Units helpers**
Done when: conversion helpers (kN↔N, m↔mm, kPa↔N/mm²) exist and are tested, and a lint rule or test fails if engine code mixes units in names.

---

## Phase 2: One beam, end to end (proof of design)

**2.1 Continuous-beam solver**
Done when: the stiffness-method solver gives moments, shears and reactions for 1–6 spans with UDLs and point loads, matching textbook examples within 0.5%.

**2.2 Pattern loading**
Done when: the solver produces moment/shear envelopes for the BS 8110 and EC2 load arrangements, and matches a worked example within 2%.

**2.3 BS 8110 beam flexure**
Done when: rectangular and flanged sections handle singly and doubly reinforced cases (K vs K′) and emit CalcSteps, matching 3 published examples within 2%.

**2.4 BS 8110 beam shear**
Done when: links are designed to cl. 3.4.5 with v ≤ max checks and CalcSteps, matching 2 examples within 2%.

**2.5 BS 8110 beam deflection and detailing**
Done when: the span/depth check with modification factors, min/max steel and spacing rules all emit CalcSteps, and the tests pass.

**2.6 Suggested fixes for beams**
Done when: each failing beam check returns at least one concrete suggestion (e.g. "increase h to 525 mm" or "use 3Y20"), and the tests confirm the suggestion would pass when applied in the test, while the engine never applies it.

**2.7 Single-beam API and calc panel**
Done when: the UI has a temporary "quick beam" form. Submitting it shows the full CalcStep list in the right panel, with failures at the top in red with ✗.

**2.8 First PDF calc sheet**
Done when: a single beam's calc sheet PDF is generated with header, assumptions, CalcSteps and summary, and a human confirms it looks fit for approval.

**2.9 EC2 beam (flexure, shear, deflection, detailing)**
Done when: the same checks as 2.3–2.5 exist for EC2, verified against EC2 worked examples within 2%. Switching the code in the quick-beam form changes the calc sheet.

> ✅ **Milestone A:** one beam, both codes, calc panel and PDF. Review the whole design here before going further.

---

## Phase 3: Project, model and canvas

**3.1 Project file and schema**
Done when: a project saves and loads as SQLite with `schema_version`, and a round-trip test preserves all data.

**3.2 Autosave and rolling backups**
Done when: changes autosave about 3 seconds after editing using atomic writes, the last 10 snapshots are kept, and a crash test (kill the process) recovers the latest snapshot on restart.

**3.3 Project setup screen**
Done when: the user can create a project choosing code, materials, covers, exposure and units, and it persists.

**3.4 Grids and storeys (typed input)**
Done when: the user can type orthogonal and skewed grids and storey levels/heights, and they appear on the canvas.

**3.5 Canvas basics**
Done when: pan, zoom, grid display, snapping to grid intersections and a storey switcher all work smoothly with 500+ elements.

**3.5c Model tree**
Done when: Sidebar → Elements shows a tree of Grids (type, angle, eye toggle saved as a view setting), Storeys (top-down, current storey marked) and the current storey's Columns, Beams, Slabs and Walls with counts, plus a project-wide Foundations section. Clicking a grid selects it, highlights it on the canvas and zooms to it; double-click or Enter opens it in Grids & Storeys; clicking a storey switches the current storey. Arrow keys move through the tree. Tree and canvas share one selection store (kind-qualified ids such as `grid:G1`).

**3.6 Place columns and beams**
Done when: the user can draw columns at nodes and beams between nodes, edit sizes in the properties panel, and undo/redo works.

**3.7 Place slabs and walls**
Done when: slab panels are detected from enclosing beams/walls, walls and cores can be drawn, and the properties are editable.

**3.8 Place foundations and soil profiles**
Done when: pad, strip and combined foundations can be assigned under columns and walls, the soil profiles page saves bearing capacity and related data, and each foundation links to a soil profile.

**3.9 DXF underlay**
Done when: importing a DXF shows it as a locked, greyed underlay that geometry can snap to, and it is never converted into structure.

**3.10 Model validation**
Done when: the validator catches floating beams, unsupported columns, open slab panels, missing sizes and missing soil links. The error list zooms to each problem, and Analyse is disabled while errors exist.

**3.11 Selection sync**
Done when: selecting an element on the canvas, in the results table or in the error list selects it in all three.

**3.12 3D view**
Done when: the 3D view shows all storeys as extruded beams, columns, slabs, walls and foundations from the same model. The user can rotate, pan, zoom and use Top/Front/Side/Iso presets, and a 15-storey model stays smooth.

**3.13 3D selection, status colours and split view**
Done when: clicking an element in 3D selects it everywhere and opens its calc panel, elements show status colours in 3D, storeys can be hidden, and Split view keeps 2D and 3D in sync.

---

## Phase 4: Loads and analysis

**4.1 Load types and cases**
Done when: the user selects which load types apply, defines area/line/point loads, and the code's combinations are generated with tests.

**4.2 Slab load distribution**
Done when: one-way and two-way slab loads go to the supporting beams (tributary or yield-line method, per code), with CalcSteps, verified against a hand calc.

**4.3 Load takedown through the building**
Done when: reactions flow beam → column → foundation over all storeys. A 4-storey test building matches a hand takedown within 2%.

**4.4 Wind loads**
Done when: wind pressures are calculated to BS 6399-2 / EN 1991-1-4 from user parameters, storey forces are distributed to walls/cores by relative stiffness, and the results are verified against a worked example.

**4.5 Braced-structure warning**
Done when: a building over a set height with no walls/cores triggers a clear warning before analysis, and the assumption is printed on the calc sheets.

**4.6 Dependency graph and out-of-date tracking**
Done when: editing any element or load marks exactly the right downstream elements `out_of_date` (tested on the 4-storey model), and nothing re-runs automatically.

**4.7 Analyse and re-run jobs**
Done when: "Analyse/Design" runs as a background job with progress and cancel, and "Re-run out-of-date" redesigns only stale elements in dependency order.

**4.8 Takedown view (spec 17 step 4, "17b")**
Done when: after analysis, the selected column/wall shows its takedown trace (engine CalcSteps) in the Calculations panel, and a Column loads table lists each column/wall base with Gk, Qk, Qk,reduced and the ULS total per code combination (engine values and combination text), with synced selection and CSV export. Nothing is computed in the UI.

> Build order (founder, 2026-11-30): 4.6-4.8 (spec 17) before 4.4-4.5 (spec 16).
>
> Build order (founder, 2026-12-02): 5.1 (spec 18, beams in the building) next, before 4.4-4.5 (spec 16); beams take gravity loads only in the braced method.
>
> Build order (founder, 2026-12-09): after 5.2 (spec 19), 5.3 (spec 20, braced columns) → 5.5-5.6 (spec 22, foundations) → 4.4-4.5 (spec 16, wind) → 5.4 (spec 21, walls). Braced columns carry no wind, so columns and pads complete a braced building end to end first.

---

## Phase 5: Element design (both codes)

For each unit: CalcSteps, suggested fixes and verification tests within 2% **for both BS 8110 and EC2**.

**5.1 Beams in the building model**
Done when: every beam in the model is designed using its envelope from the takedown, and clicking a beam on the canvas opens its calc panel.

> Spec 18 step 4 (founder, 2026-12-02), after the step 3 verification: two-layer tension bars and mixed sizes in a layer (e.g. 3Y25 + 2Y16), spacing between layers per code (VERIFY), d from the bar centroid. With one layer and the Y25 largest main bar, support B of the 4-storey fixture's internal x lines fails under BS 8110 (As,req 1479 > 3Y25 = 1473 mm²).

**5.2 One-way and two-way slabs**
Done when: slab flexure, shear, deflection and detailing pass the verification tests, and slabs show their status on the canvas.

**5.3 Braced columns**
Done when: axial plus uniaxial and biaxial bending, slenderness (braced) and detailing pass the verification tests.

**5.4 Shear walls and cores**
Done when: cantilever design for wind plus gravity passes the verification tests.

**5.5 Pad foundations**
Done when: bearing, bending, one-way shear, punching shear and detailing pass the verification tests, and use the linked soil profile.

**5.6 Strip and combined foundations**
Done when: the same as 5.5 for strip and combined footings.

**5.7 Engineer overrides**
Done when: the user can force reinforcement only after entering a reason, a failing override shows the hatch pattern on the canvas, and the override is stored with its reason, user and time.

**5.8 Results overview table**
Done when: a filterable table lists every element with status, utilisation and code, and stays in sync with the canvas.

---

## Phase 6: Outputs

**6.1 Structural Notes** (spec 24, rewritten by the founder 2026-12-25)
Done when: the "Check when done" list of spec 24 is met: one PDF book (cover, contents, overrides, design basis, structural layout, load path, element modules, bar schedule, summary), with or without explanations. Overrides print in red with "✗ FAILS – check again (engineer override)".
Steps (founder, 2026-12-25): **24a** assembly and formal book (24a-1 the book in the engine, 24a-2 job, endpoint and out-of-date guard); **24b** analysis diagrams and load path; **24c** plans, key plans, detailing views and bar schedule extracts; **24d** explanations library; **24e** print dialog and Reports tab (report number, revision, date and status saved with the project: flagged model change). Unbuilt modules are refused by the endpoint ("comes in 24b/24c"); the explanations flag arrives with 24d; header fields are request-only until 24e.

**6.2 Bar bending schedule**
Done when: a BBS to BS 8666 shape codes is generated from the detailing, and the totals match a manually prepared BBS for the test building.

**6.3 Drawing scene generator**
Done when: the engine produces vector drawing scenes (elevation and sections) for beams, slabs, columns and foundations, and snapshot tests pass.

**6.4 Drawing editor (parametric)**
Done when: the user can adjust bar labels, notes, title block and annotation positions; edits persist; and changing a bar size updates the design check (it never just redraws).

**6.5 Drawings to PDF**
Done when: member drawings print to A3/A4 with title block and scale bar, readable in black and white.
Order (founder, 2026-12-24): 6.5a, 6.5b and 6.5c-1 done; then spec 28 (Ribbon v2, built on main): **28a** tokens, fonts and theme option, **28b** ribbon regrouping, hidden tools and contextual tab; then **6.5c-2** (print dialog, in the new ribbon); then **6.6**.

**28a / 28b Ribbon v2 and design tokens** (spec 28)
Done when: the "Check when done" list of spec 28 is met.

**6.6 Drawings to DXF** (pulled forward from v1.1, founder)
Done when: the same drawing scenes export to DXF at 1:1 in mm with layers S-OUTLINE, S-BARS, S-DIMENSIONS, S-TEXT, S-LEADERS, S-GRID and architectural ticks on dimensions.

**29a–29d 3D load path viewer** (spec 29, founder 2026-12-26)
Done when: the "Check when done" list of spec 29 is met.
Steps: **29a** engine data (`GET /results/load-path`, beam service deflections); **29b** second window and arrows; **29c** diagrams and deflected shape; **29d** trace and storey stepping. The steps keep the spec's own numbers because 7.x is Phase 7 below.
Order (founder, 2026-12-26): starts only after spec 24 is finished (24e); then specs 16 (wind), 21 (walls) and 27 (packaging) follow it.

---

## Phase 7: Hardening and release

**7.1 Full-building verification**
Done when: a real 4-storey building is designed end to end in **both** codes, and every element matches independent hand calcs within 2% (record the evidence in `/docs/verification/`).

**7.2 Performance**
Done when: a 15-storey, roughly 2,000-element model validates, analyses and designs in under 60 seconds on a mid-range laptop, and the canvas stays smooth.

**7.3 Error handling and crash recovery**
Done when: an engine crash, a corrupt file and a disk-full situation each show a clear message, and no data is lost beyond the last autosave.

**7.4 Installer**
Done when: a Windows installer is produced by Electron Builder with the bundled Python engine, and it installs and runs on a clean machine with no Python installed.

**7.5 Pilot with a firm**
Done when: at least one external engineer completes a real job in the app and their feedback is logged as v1.1 issues.

> ✅ **Milestone B: v1.0 done** (the definition in `project-overview.md` is met).

---

## After v1.0 (not broken down yet)
- v1.1: stairs, retaining walls, flat slabs, raft, pile, DXF export, curved grids, DWG converter
- v2: frame analysis and sway design, AI assistant, licensing, web version, DWG auto-recognition
