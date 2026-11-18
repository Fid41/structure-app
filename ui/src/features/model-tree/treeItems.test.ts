import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { sectionKey, treeRows, type TreeRow } from "./treeItems";

// Engine view of the sample project (engine/tests/api/test_ui_fixture_plan_view.py):
// grids G1 (orthogonal) and G2 (skewed 17.5°, hidden); storeys GF (±0.000), L1 (+3.500);
// GF: 2 columns, 1 wall; L1: 1 column, 2 beams, 2 slabs, 1 wall; 3 foundations.
const SAMPLE = plan.sample as GridsStoreysView;
const NONE = new Set<string>();

const summary = (rows: TreeRow[]) =>
  rows.map((row) => {
    switch (row.kind) {
      case "section":
        return [row.level, row.label, row.count, row.detail, row.expanded];
      case "grid":
        return [row.level, row.label, row.visible];
      case "storey":
        return [row.level, row.label, row.levelText, row.current];
      case "category":
        return [row.level, row.label, row.count];
    }
  });

describe("model tree rows", () => {
  it("lists grids, storeys top-down, the current storey's elements and foundations", () => {
    expect(summary(treeRows(SAMPLE, null, NONE))).toEqual([
      [1, "Grids", 2, null, true],
      [2, "G1 · orthogonal", true],
      [2, "G2 · skewed 17.500°", false],
      [1, "Storeys", 2, null, true],
      [2, "Level 1", "+3.500", false],
      [2, "Ground floor", "±0.000", true], // lowest storey is current by default
      [1, "Elements", null, "Ground floor", true],
      [2, "Columns", 2],
      [2, "Beams", 0],
      [2, "Slabs", 0],
      [2, "Walls", 1],
      [1, "Foundations", 3, null, false],
    ]);
  });

  it("follows the current storey", () => {
    const rows = treeRows(SAMPLE, "L1", NONE);
    expect(rows.filter((r) => r.kind === "storey").map((r) => [r.label, r.current])).toEqual([
      ["Level 1", true],
      ["Ground floor", false],
    ]);
    expect(
      summary(rows.filter((r) => r.kind === "category" || r.key === sectionKey("elements"))),
    ).toEqual([
      [1, "Elements", null, "Level 1", true],
      [2, "Columns", 1],
      [2, "Beams", 2],
      [2, "Slabs", 2],
      [2, "Walls", 1],
    ]);
  });

  it("uses selection keys for grids and storeys and section keys as parents", () => {
    const rows = treeRows(SAMPLE, null, NONE);
    expect(
      rows.filter((r) => r.kind === "grid" || r.kind === "storey").map((r) => [r.key, r.parent]),
    ).toEqual([
      ["grid:G1", "section:grids"],
      ["grid:G2", "section:grids"],
      ["storey:L1", "section:storeys"],
      ["storey:GF", "section:storeys"],
    ]);
  });

  it("hides the rows of a collapsed section", () => {
    const rows = treeRows(SAMPLE, null, new Set([sectionKey("grids"), sectionKey("elements")]));
    expect(rows.map((r) => r.key)).toEqual([
      "section:grids",
      "section:storeys",
      "storey:L1",
      "storey:GF",
      "section:elements",
      "section:foundations",
    ]);
    expect(rows[0]).toMatchObject({ expandable: true, expanded: false });
  });

  it("gives each row its position among its siblings", () => {
    const rows = treeRows(SAMPLE, null, NONE);
    expect(rows.find((r) => r.key === "section:storeys")).toMatchObject({
      posinset: 2,
      setsize: 4,
    });
    expect(rows.find((r) => r.key === "grid:G2")).toMatchObject({ posinset: 2, setsize: 2 });
    expect(rows.find((r) => r.key === "category:walls")).toMatchObject({ posinset: 4, setsize: 4 });
  });

  it("an empty project shows empty sections that cannot expand", () => {
    expect(summary(treeRows(plan.empty as GridsStoreysView, null, NONE))).toEqual([
      [1, "Grids", 0, null, false],
      [1, "Storeys", 0, null, false],
      [1, "Elements", null, null, true],
      [2, "Columns", 0],
      [2, "Beams", 0],
      [2, "Slabs", 0],
      [2, "Walls", 0],
      [1, "Foundations", 0, null, false],
    ]);
    expect(treeRows(null, null, NONE)).toEqual([]);
  });
});
