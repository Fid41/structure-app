# 24 – Structural Notes (Report Builder)

> Build units: 6.1 · Depends on: 06, 15, 18–22, 25, 26, 28 · Replaces the earlier "Report Builder (Project Calc Sheets)" version of this spec.

## 1. Goal
Produce **Structural Notes**: one printable PDF book about the structure currently being designed, written module by module and element by element. For each element it covers the loads and load path, the analysis (bending moment and shear force), the design checks with their clauses, the materials (concrete grade, steel strength, cover), the detailing and the bar bending schedule. One book serves two readers: with **explanations on** it reads like a textbook about this building; with them **off** it is a formal, approval-ready calculation report.

## 2. Design

### 2.1 Book structure (modules = chapters)
1. **Cover page:** project, client, engineer, checker, revision, date, status, company logo.
2. **Contents** with page numbers (two-pass build).
3. **Overrides page** (if any): every engineer override, its element, value and reason; failed overrides in red with "✗ FAILS – check again (engineer override)". Always near the front.
4. **Module 1 – Design basis:** code and edition (e.g. BS 8110 Amd 3 / EC2 UK NA), partial factors, concrete grade(s) and fcu/fck, steel grades fy/fyv, nominal cover by element, exposure, fire assumptions, unit weights, imposed loads by use, load combinations, wind parameters (when spec 16 exists), soil data and allowable bearing, analysis assumptions (braced frame, sub-frame method, no redistribution, pinned/fixed bases).
5. **Structural layout:** a labelled plan of every storey (grid lines and bubbles, levels, every column, beam, slab, wall and footing with its name), so every name used in the book can be found on the building. Modules 3–7 each open with the storey plans again, with that module's element type emphasised. Plans come from the same plan data as the app's 2D plan, drawn black on white at a stated scale.
6. **Module 2 – Load path:** how load travels roof → slabs → beams → columns → foundations. Per floor: slab loads (Gk, Qk) and the distribution method (45° / Table 3.15 coefficients). Per column chain: the load take-down table floor by floor (spec 15), with imposed-load reduction shown. A simple schematic of one typical column's load path.
7. **Module 3 – Slabs**, **Module 4 – Beams**, **Module 5 – Columns**, **Module 6 – Walls** (when spec 21 exists), **Module 7 – Foundations.** Each element section has, in order:
   - a. **Description and key plan:** name, storey, grid position, size, spans/height, supports, member group ("typical of …"), with a small **key plan** of its storey (outlines and grid bubbles, faint) with this element (and the other members of its group on that storey) highlighted and labelled, so the reader can find it on the building.
   - b. **Materials:** fcu/fck, fy, fyv, cover used for this element.
   - c. **Loads:** characteristic loads acting on it and where they come from (which slab, wall, beam reaction), and the ULS combinations used.
   - d. **Analysis:** bending moment and shear force diagrams drawn from the stored results (beams: per span, with max sagging/hogging and shear marked; slabs: moment coefficients and values per direction; columns: axial load and end moments per storey, slenderness; foundations: soil pressure, design moments and shears at critical sections).
   - e. **Design checks:** the stored calc steps — clause · formula · values · result · OK/FAIL — exactly as the calc sheet (spec 06), with utilisation.
   - f. **Detailing:** the element's member drawing views (spec 26) at a reduced but stated scale, and its bar list.
   - g. **Bar schedule extract:** the BBS rows for this element (spec 25).
8. **Module 8 – Bar bending schedule:** the full schedule (or the part matching the chosen elements) with totals by size and storey.
9. **Module 9 – Summary:** a table of every element in the book — size, reinforcement, governing check, utilisation, status — plus all warnings.

### 2.2 Explanations (switchable)
- When **"Include explanations"** is ticked, each design step and each module gets a short plain-language paragraph: what is being checked, why the clause applies, and what the result means for this element ("The span/effective-depth ratio controls deflection without a full calculation; here 10.8 is well below the 23.0 allowed, so deflection is satisfied.").
- Explanations come from a **deterministic text library in the engine**, one template per calc-step kind and per module, filled with the engine's own values. No AI, no network: the same project always gives the same book. Every number in an explanation is a value the engine computed; the template never introduces a number of its own.
- Explanations are written for BS 8110 and EC2 separately where the clauses differ. A step kind without a template prints no explanation (and a test lists any such gaps).
- With explanations off, the book is the formal calc report: same steps, values and clauses, no paragraphs.

### 2.3 Choosing what to print (print dialog)
- **Coverage:** "Typical elements only" (the first member of each detailing group, with "typical of B1+B2, B13+B14 …" and the others listed in the summary), "All elements", or "Selected elements" (current selection or a picker by type/storey).
- **Modules:** tick which modules to include (all by default).
- **Include explanations:** on/off.
- **Paper:** A4 portrait for text, with drawing extracts at a stated reduced scale (never "not to scale" without saying so).
- **Header:** the project title block from 6.4b (company, project, drawn/checked) plus report number, revision, date, status.
- **Out-of-date elements:** generation is blocked until they are re-run, or the engineer explicitly excludes them (listed on the summary page as "excluded – out of date").
- **Provisional marks:** if bar marks are provisional, the banner prints on every page, as on the BBS.

## 3. Implementation (plan each step first; stop at 700 production lines per step)
- **24a – Assembly & formal book:** `engine/reports/notes/` assembles cover, contents (two-pass), overrides page, design basis, element sections (a–c, e) reusing the spec 06 renderer, summary. Endpoint `POST /results/notes.pdf {coverage, element_ids?, modules, explanations, header}` as a job (progress, cancel) on the existing job runner. Deterministic bytes.
- **24b – Analysis diagrams & load path:** vector BMD/SFD from stored stations; column load take-down tables; one load-path schematic. Values on diagrams equal the stored results (test).
- **24c – Plans and detailing in the book:** engine-drawn storey plans and per-element key plans (from the model geometry and grid, using the plan-label rules so names never overlap; highlighted element in a heavier line/hatch that reads in black and white); drawing views from the spec 26 scenes at a stated scale; BBS extracts and Module 8 from spec 25.
- **24d – Explanations library:** templates per step kind and module (BS 8110 and EC2), filled from engine values; gap test; snapshot of one explained beam section.
- **24e – Print dialog & Reports tab:** Reports → Report → "Structural notes…": coverage, modules, explanations, header, out-of-date handling, progress, save through the existing desktop save. File name "<project> – structural notes – <date>.pdf".

## 4. Dependencies
- Specs: 06 (calc sheet renderer), 15 (load take-down), 18–22 (element designs), 25 (BBS), 26 (drawings), 28 (ribbon: Reports tab). Wind (16) and walls (21) join the book when built.

## 5. Scope limits
- PDF only (Word export later).
- No digital signatures.
- No AI-written text; explanations are fixed templates filled with engine values.
- Explanations describe what the engine did; they do not offer design advice beyond the stored checks and suggestions.

## 6. Check when done
- [ ] A full 4-storey book generates with a correct contents page, both with and without explanations.
- [ ] "Typical only" covers one element per detailing group and lists the rest in the summary; "All" covers every element.
- [ ] Every number in the book (diagrams, tables, explanations) matches the stored engine result (test).
- [ ] The overrides page lists every override; failed overrides print in red text that also reads in black and white.
- [ ] Out-of-date elements block generation unless excluded.
- [ ] The same project gives identical bytes on rebuild.
- [ ] Every element section has a key plan with that element highlighted; every module starts with labelled storey plans; every element name in the book appears on a plan.
- [ ] Prints well in black and white; drawing extracts and plans state their scale.
- [ ] progress-tracker.md updated for unit 6.1.
