// Spec 13 step 3, display only: edge lines (merged per type, the current storey stronger by a
// vertex alpha), the grid lines at the current storey's floor, the automatic colour mode, and
// the edge build time on the 15-storey model.
import { describe, expect, it } from "vitest";
import { FIFTEEN_STOREY_ELEMENTS, fifteenStoreys, sceneView, square } from "../dev/view3dPerf";
import { effectiveColourMode } from "./colours";
import {
  EDGE_ALPHA,
  EDGE_ALPHA_CURRENT,
  EDGE_ALPHA_GHOST,
  buildEdges,
  markCurrentStorey,
  type MergedEdges,
} from "./edgeBuilder";
import { buildMeshes } from "./meshBuilder";
import { buildPrisms, gridLinePoints, type Prism } from "./sceneGeometry";

const prism = (over: Partial<Prism>): Prism => ({
  id: "C1",
  kind: "column",
  outline: square(0, 0, 100),
  bottom_mm: 0,
  top_mm: 3000,
  ghost: false,
  status: "not_designed",
  storey_ids: ["S1"],
  ...over,
});

const positions = (e: MergedEdges) => [
  ...(e.geometry.getAttribute("position").array as Float32Array),
];
const alphas = (e: MergedEdges) => {
  const rgba = e.geometry.getAttribute("color").array as Float32Array;
  return Array.from({ length: rgba.length / 4 }, (_, i) => rgba[i * 4 + 3] ?? -1);
};
const round = (xs: number[]) => xs.map((x) => Math.round(x * 1000) / 1000);

describe("edge lines", () => {
  it("a box gives 12 segments: top ring, bottom ring and 4 vertical edges", () => {
    const [edges] = buildEdges([prism({})]);
    if (!edges) throw new Error("edges");
    const p = positions(edges);
    expect(p.length / 3).toBe(24); // 12 segments × 2 ends
    const segments = Array.from({ length: 12 }, (_, i) => p.slice(i * 6, i * 6 + 6));
    const tops = segments.filter((s) => s[2] === 3000 && s[5] === 3000);
    const bottoms = segments.filter((s) => s[2] === 0 && s[5] === 0);
    const verticals = segments.filter((s) => s[2] !== s[5]);
    expect([tops.length, bottoms.length, verticals.length]).toEqual([4, 4, 4]);
    expect(verticals.map((s) => [s[0], s[1]])).toEqual([
      [-100, -100],
      [100, -100],
      [100, 100],
      [-100, 100],
    ]);
    expect(round(alphas(edges))).toEqual(Array.from({ length: 24 }, () => EDGE_ALPHA));
  });

  it("an L-shaped outline gets one vertical edge per corner (6)", () => {
    const outline = [
      { x_mm: 0, y_mm: 0 },
      { x_mm: 2000, y_mm: 0 },
      { x_mm: 2000, y_mm: 1000 },
      { x_mm: 1000, y_mm: 1000 },
      { x_mm: 1000, y_mm: 2000 },
      { x_mm: 0, y_mm: 2000 },
    ];
    const [edges] = buildEdges([prism({ kind: "slab", outline, bottom_mm: 2850 })]);
    if (!edges) throw new Error("edges");
    const p = positions(edges);
    const verticals = Array.from({ length: p.length / 6 }, (_, i) => p.slice(i * 6, i * 6 + 6))
      .filter((s) => s[2] !== s[5])
      .map((s) => [s[0], s[1]]);
    expect(verticals).toEqual(outline.map((q) => [q.x_mm, q.y_mm]));
  });

  it("one edge geometry per type, ghosted foundations apart and faint", () => {
    const edges = buildEdges([
      prism({ id: "C1" }),
      prism({ id: "C2", outline: square(6000, 0, 100) }),
      prism({ id: "B1", kind: "beam" }),
      prism({ id: "F1", kind: "foundation", storey_ids: [], ghost: true }),
      prism({ id: "F2", kind: "foundation", storey_ids: [] }),
    ]);
    expect(edges.map((e) => [e.key, positions(e).length / 3])).toEqual([
      ["column", 48],
      ["beam", 24],
      ["foundation-ghost", 24],
      ["foundation", 24],
    ]);
    const ghost = edges.find((e) => e.ghost);
    if (!ghost) throw new Error("ghost edges");
    expect(round(alphas(ghost))).toEqual(
      Array.from({ length: 24 }, () => EDGE_ALPHA_GHOST),
    );
  });

  it("the current storey's edges are stronger; changing storey rewrites only the two", () => {
    const edges = buildEdges([
      prism({ id: "C1", storey_ids: ["S1"] }),
      prism({ id: "C2", storey_ids: ["S1", "S2"], outline: square(6000, 0, 100) }),
      prism({ id: "C3", storey_ids: ["S2"], outline: square(0, 5000, 100) }),
    ]);
    const [columns] = edges;
    if (!columns) throw new Error("columns");
    const strength = () => {
      const a = alphas(columns);
      return [0, 24, 48].map((start) => round([a[start] ?? -1])[0]); // C1, C2, C3
    };
    markCurrentStorey(edges, null, "S1");
    expect(strength()).toEqual([EDGE_ALPHA_CURRENT, EDGE_ALPHA_CURRENT, EDGE_ALPHA]);
    markCurrentStorey(edges, "S1", "S2");
    expect(strength()).toEqual([EDGE_ALPHA, EDGE_ALPHA_CURRENT, EDGE_ALPHA_CURRENT]); // C2 spans both
    markCurrentStorey(edges, "S2", null);
    expect(strength()).toEqual([EDGE_ALPHA, EDGE_ALPHA, EDGE_ALPHA]);
  });
});

describe("grid lines at the current storey's floor", () => {
  const grid = {
    id: "G1",
    visible: true,
    lines: [{ start: { x_mm: 0, y_mm: -1500 }, end: { x_mm: 0, y_mm: 6500 } }],
  };
  const hidden = { ...grid, id: "G2", visible: false };
  const model = sceneView({ grids: [grid, hidden] });

  it("z follows the current storey; the lowest without one or for an unknown id", () => {
    expect(gridLinePoints(model, "S2")).toEqual([0, -1500, 3500, 0, 6500, 3500]);
    expect(gridLinePoints(model, "S1")).toEqual([0, -1500, 0, 0, 6500, 0]);
    expect(gridLinePoints(model, null)).toEqual([0, -1500, 0, 0, 6500, 0]);
    expect(gridLinePoints(model, "gone")).toEqual([0, -1500, 0, 0, 6500, 0]);
  });

  it("follows a storey whose level moved (the engine restacked the storeys)", () => {
    const moved = sceneView({
      grids: [grid],
      storeys: [
        { id: "S1", bottom_mm: -500, top_mm: 3500 },
        { id: "S2", bottom_mm: 3500, top_mm: 7000 },
      ],
    });
    expect(gridLinePoints(moved, "S1")[2]).toBe(-500);
  });
});

describe("automatic colour mode", () => {
  const model = (status: string) =>
    sceneView({
      columns: [{ id: "C1", status: "not_designed" }],
      beams: [{ id: "B1", status }],
    });

  it("Type while nothing is designed, Status once anything has a status; a choice wins", () => {
    expect(effectiveColourMode(null, model("not_designed"))).toBe("type");
    expect(effectiveColourMode(null, model("pass"))).toBe("status");
    expect(effectiveColourMode(null, model("out_of_date"))).toBe("status");
    expect(effectiveColourMode(null, null)).toBe("type");
    expect(effectiveColourMode("status", model("not_designed"))).toBe("status");
    expect(effectiveColourMode("type", model("fail"))).toBe("type");
  });
});

describe("build time with edges (founder: measure on 15 storeys)", () => {
  it("prisms, merged meshes and merged edges for 2584 elements", () => {
    const model = fifteenStoreys();
    const grey = () => [0.5, 0.5, 0.5] as const;
    buildEdges(buildPrisms(model)); // warm up
    const edgesOnly: number[] = [];
    const all: number[] = [];
    for (let run = 0; run < 3; run++) {
      const prisms = buildPrisms(model);
      let start = performance.now();
      const edges = buildEdges(prisms);
      edgesOnly.push(performance.now() - start);
      start = performance.now();
      const meshes = buildMeshes(buildPrisms(model), grey);
      buildEdges(buildPrisms(model));
      all.push(performance.now() - start);
      expect(meshes.reduce((n, m) => n + m.ranges.size, 0)).toBe(FIFTEEN_STOREY_ELEMENTS);
      expect(edges.reduce((n, e) => n + e.geometry.getAttribute("position").count, 0)).toBe(
        FIFTEEN_STOREY_ELEMENTS * 24,
      );
    }
    const ms = (ts: number[]) => ts.map((t) => t.toFixed(1)).join(", ");
    console.info(
      `3D edges, 15 storeys: ${ms(edgesOnly)} ms; prisms + meshes + edges ${ms(all)} ms`,
    );
    expect(Math.min(...edgesOnly)).toBeLessThan(200);
    expect(Math.min(...all)).toBeLessThan(1000);
  });

  it("changing the current storey rewrites only that storey's alphas", () => {
    const edges = buildEdges(buildPrisms(fifteenStoreys()));
    const start = performance.now();
    markCurrentStorey(edges, "S1", "S2");
    const took = performance.now() - start;
    console.info(`3D current-storey edges change: ${took.toFixed(2)} ms`);
    expect(took).toBeLessThan(20);
  });
});
