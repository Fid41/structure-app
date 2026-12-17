# 25 – Bar Bending Schedule

> Build units: 6.2 · Depends on: 18–23

## 1. Goal
Generate a site-ready bar bending schedule from the detailed design, to BS 8666 shape codes, with weights and totals.

## 2. Design
- **Source:** reinforcement from every designed element (including overrides). Bars need detailing data (lengths, laps, anchorage, hooks), so add a **detailing step** per element type: anchorage and lap lengths per code (BS 8110 cl. 3.12.8; EC2 cl. 8.4/8.7), curtailment (simplified rules), and link shapes.
- **Schedule columns** (BS 8666 format): Member · Bar mark · Type & size · No. of members · No. in each · Total no. · Length of each (mm) · Shape code · A · B · C · D · E/R.
- Shape codes: 00, 11, 12, 13, 21, 51 (links) at minimum.
- **Totals:** weight by bar size (kg/m from the standard table) and grand total in tonnes. Optional wastage %.
- Bar marks are unique per member type and match the drawings (spec 26).
- Bar marks are assigned in a fixed order (storey, member id, bar position: bottom, top, links), so the same model always gives the same marks. Renumbering marks after a revision (keeping issued marks stable) is deferred.
- Output: PDF (A4 landscape) and CSV/Excel-friendly CSV.

## 3. Implementation

### Step 1: Detailing data
```
engine/detailing/: anchorage and lap lengths per code, bar lengths with
curtailment rules, link dimensions. Tests vs hand calcs.
```

### Step 2: Schedule generation
```
engine/detailing/bbs.py: generate rows with BS 8666 shape codes and dimensions,
bar marks, weights, totals. Verify the 4-storey fixture BBS totals against a
manually prepared BBS (or your own Excel BBS) within 2%.
```

### Step 3: Output
```
PDF (A4 landscape, header, page totals, grand total) and CSV export from
Sidebar → Reports.
```

## 4. Dependencies
- Specs: 18–23
- Reference: BS 8666 shape codes, your Excel bar bending schedule

## 5. Scope limits
- Standard shape codes only (others later)
- No cutting optimisation

## 6. Check when done
- [ ] Shape codes and dimensions are correct for each bar type
- [ ] The fixture total weight matches a manual BBS within 2%
- [ ] Bar marks match the drawings
- [ ] PDF and CSV both export
- [ ] progress-tracker.md updated for unit 6.2
