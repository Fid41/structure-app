# Spec 28 — Ribbon v2 and design tokens

Source: `docs/design/figma-extract.md` (readable extract of `docs/design/METTA_Struct_UI.fig`), screens **21d Ribbon reference**, **21c Structure Model – Beams tab**, **17b**, **PREVIEW Dark**, and the colour/type tokens. PNG exports, if present, are in `docs/design/screens/`.

## Goal

The app gets the ribbon and the look of the Figma design: tabs regrouped by member type, a contextual tab on selection, and the Figma colour and font tokens in light and dark. Everything built after this spec (spec 24 onward) is built in the new look.

## Design

### 1. Tokens

- Replace the app's colour tokens with the Figma variables (`bg/*`, `border/*`, `text/*`, `brand/*`, `accent/rebar`, `status/*`, `member/*`), light and dark values exactly as in the extract. One central token file; no colour literals in components (extend the existing lint/scan if there is one).
- Map existing semantic uses: accent → `brand/primary`; pass/fail/check → `status/ok|fail|warn` (+ `-soft` backgrounds); plan/3D member colours → `member/beam|column|slab|wall` (footings: use `member/column` unless a token is added — report the choice).
- Theme: Light (default), Dark, and **Follow Windows theme** (new option in Settings → Appearance).

### 2. Fonts

- App UI: **IBM Plex Sans** (Regular, Medium, SemiBold) and **IBM Plex Mono** (Regular, SemiBold) for numbers/tables, bundled locally (offline app; SIL OFL licence — include the licence file). Type styles: Display 28/36, Title 20/28, Heading 16/24, Body 14/20, Body Strong 14/20 Medium, Small 12/16, Label/Mono/Metric as in the extract.
- **Drawing scenes, the drawings viewer sheet, calc-sheet/BBS/drawing PDFs and DXF keep Inter** — the engine measures text with it. Do not change any engine or PDF font.

### 3. Ribbon

Tabs, in order (Figma 21d), each with its groups. Populate them with the **commands that already exist**; regroup, don't reinvent.

| Tab | Groups (Figma) |
|---|---|
| File | Project (New, Open, Recent, Save, Save as) · Exchange (Import DXF, exports that exist) · Setup (Project settings) · Exit |
| Home | Import (underlay/layers that exist) · Grid & storeys shortcuts · Help |
| Grid & Storeys | Storeys · Grid |
| Columns | Create · Edit · Design · Output |
| Beams | Create · Edit · Supports & loads · Design · Output |
| Slabs | Create · Edit · Design · Output |
| Walls | (only tools that exist; hide the tab if none) |
| Foundations | Create (pad, strip, combined, strap) · Soil · Design · Output |
| Loads | Cases · Assign · Check |
| Analysis | Run · Results |
| Design | Run (Design all/selected/re-run) · Settings · Review |
| Detailing | Details (drawings) · Bars (BBS) · Sheets (print, when 6.5 lands) |
| Reports | Report · Export |

Rules:
- **Unbuilt tools are hidden**, not greyed (DWG import, pile cap, raft, retaining wall, staircase, Learn, AI guide, Word/Excel export, worked examples, templates, single element…). A tab with no built tools is hidden.
- **No command may be lost.** Every command reachable in the current ribbon/menus must be reachable in v2. Any existing command with no Figma home goes in the closest tab's group; list these in the report.
- **Contextual tab:** selecting a member switches to its tab (beam → Beams, column → Columns, slab → Slabs, footing → Foundations). Only on a selection change made by the user in the plan/3D/explorer — never while typing, and not when the user has just picked a tab manually in the last action.
- Keyboard shortcuts, undo/redo and existing tooltips stay as they are.
- The model explorer (left) stays as it is. **Grid-based member names (C-A1, B-1/A-B) are not in this spec.**

## Implementation

- UI only. **No engine, API, model or file-format change.** If one seems needed, stop and report.
- Recorded-session UI tests updated for the new tab locations; no engine test changes.
- Steps (stop at 700 production lines each): 28a tokens + fonts + theme option; 28b ribbon regrouping + hidden tools + contextual tab.

## Dependencies

Specs 1–26 (the commands it regroups). Runs in parallel with 6.5b/6.5c-1 (engine work); must be merged **before 6.5c-2** (the print dialog adds a ribbon entry).

## Scope limits

Not in this spec: dashboard, single-element design, workflow stepper, redesigned design/BBS screens, grid naming, AI guide, Learn mode, DWG import, new exports, retaining walls, stairs, piles, raft. Bar notation stays Y/R as decided (the mock-ups' T labels are not adopted).

## Check when done

- [ ] Every pre-v2 command is reachable (a test lists commands before/after and compares).
- [ ] Light, dark and follow-Windows themes all use only tokens; contrast of text on surfaces ≥ 4.5:1.
- [ ] Contextual tab works from plan, 3D and explorer, and doesn't steal focus while typing.
- [ ] Hidden tools: none of the unbuilt features appear anywhere.
- [ ] Drawing sheet and PDFs still render in Inter, black on white (existing tests unchanged).
- [ ] Usable at 1366 px width with no horizontal scroll; ribbon groups collapse sensibly.
- [ ] Manual comparison against the Figma PNGs (21c, 21d, PREVIEW Dark) by the user.
