# 24 – Report Builder (Project Calc Sheets)

> Build units: 6.1 · Depends on: 06, 18–23

## 1. Goal
Produce one complete, approval-ready calc document for the whole project or for selected elements.

## 2. Design
- **Report builder screen:** choose elements (all, by type, by storey, or a selection), sections to include, and cover page details (project, client, engineer, checker, revision, logo upload).
- **Document order:**
  1. Cover page
  2. Contents (with page numbers)
  3. Design basis: code, materials, covers, loads, combinations, wind parameters, assumptions (braced structure, no redistribution, allowable bearing, etc.)
  4. Load takedown summary table (columns and foundations)
  5. Element sections: slabs → beams → columns → walls → foundations, each in the spec 06 format
  6. Summary table of all elements and statuses
- **Overrides:** printed in red with "✗ FAILS – check again (engineer override)" and the reason. Also listed on a dedicated "Overrides" page near the front so reviewers can't miss them.
- **Out-of-date elements:** report generation is blocked until they are re-run (or the user explicitly excludes them).
- Logo stored in the project.

## 3. Implementation

### Step 1: Report assembly
```
engine/reports/project_report.py: assemble sections per spec 24 §2 reusing the
spec 06 element renderer. Contents with page numbers (two-pass build).
```

### Step 2: Builder UI
```
Sidebar → Reports: element picker, section toggles, cover details, logo upload,
Generate (as a background job with progress), save dialog.
```

### Step 3: Guards
```
Block if any selected element is out_of_date (offer "Re-run" or "Exclude").
Overrides page. Test: a project with overrides shows them on the overrides page
and in red in sections.
```

## 4. Dependencies
- Specs: 06, 18–23

## 5. Scope limits
- PDF only (Word export later)
- No digital signatures

## 6. Check when done
- [ ] A full 4-storey report generates with a correct contents page
- [ ] The overrides page lists every override
- [ ] Out-of-date elements block generation
- [ ] Prints well in black and white
- [ ] progress-tracker.md updated for unit 6.1
