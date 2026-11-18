import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { flattenTree, toggled } from "./flatten";

// The engine's tree of the sample project (engine/tests/api/test_ui_fixture_plan_view.py).
const SAMPLE = plan.sample as GridsStoreysView;
const TREE = SAMPLE.tree;

const keys = (expanded: string[]) =>
  flattenTree(TREE, new Set(expanded)).map((r) => [r.node.key, r.level]);

describe("flattenTree", () => {
  it("shows the engine's default expanded nodes", () => {
    expect(SAMPLE.tree_expanded).toEqual(["project", "grids", "storeys"]);
    expect(keys(SAMPLE.tree_expanded)).toEqual([
      ["project", 1],
      ["grids", 2],
      ["grid:G1", 3],
      ["grid:G2", 3],
      ["storeys", 2],
      ["storey:L1", 3],
      ["storey:GF", 3],
      ["foundations", 2],
    ]);
  });

  it("walks only expanded nodes, at any depth", () => {
    expect(keys(["project", "grids", "grid:G1", "grid:G1/x", "storey:GF"])).toEqual([
      ["project", 1],
      ["grids", 2],
      ["grid:G1", 3],
      ["grid:G1/x", 4],
      ["grid:G1/x/A", 5],
      ["grid:G1/x/B", 5],
      ["grid:G1/y", 4],
      ["grid:G2", 3],
      ["storeys", 2],
      ["foundations", 2],
    ]); // storey:GF is expanded but its parent is not, so it is not shown
    expect(keys([])).toEqual([["project", 1]]);
    expect(flattenTree(null, new Set())).toEqual([]);
  });

  it("gives parents, positions and expandability", () => {
    const rows = flattenTree(TREE, new Set(["project", "storeys", "storey:GF"]));
    const gf = rows.find((r) => r.node.key === "storey:GF");
    expect(gf).toMatchObject({ parentKey: "storeys", posinset: 2, setsize: 2, expanded: true });
    const beams = rows.find((r) => r.node.key === "storey:GF/beams");
    expect(beams).toMatchObject({ level: 4, expandable: false, expanded: false }); // 0 beams
    const columns = rows.find((r) => r.node.key === "storey:GF/columns");
    expect(columns).toMatchObject({ expandable: true, expanded: false });
    expect(rows[0]).toMatchObject({ parentKey: null, posinset: 1, setsize: 1 });
  });
});

describe("toggled", () => {
  it("adds at the end, removes, and leaves an unchanged state alone", () => {
    expect(toggled(["project", "grids"], "grid:G1")).toEqual(["project", "grids", "grid:G1"]);
    expect(toggled(["project", "grids"], "grids")).toEqual(["project"]);
    expect(toggled(["project"], "grids", false)).toEqual(["project"]);
    expect(toggled(["project", "grids"], "grids", true)).toEqual(["project", "grids"]);
  });
});
