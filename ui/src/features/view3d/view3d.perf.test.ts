// Timing checks of the 3D view on the generated 15-storey model (2 584 elements), moved
// out of the parallel test run: they run in their own sequential pass (`vitest.perf.config.ts`,
// part of `npm run test`) so CPU contention from other test files cannot slow them. Bounds
// unchanged (founder: never loosen them).
import { describe, expect, it } from "vitest";
import { FIFTEEN_STOREY_ELEMENTS, fifteenStoreys } from "../dev/view3dPerf";
import { owners, paint } from "./colours";
import { buildEdges, markCurrentStorey } from "./edgeBuilder";
import { buildMeshes } from "./meshBuilder";
import { buildPrisms } from "./sceneGeometry";

const grey = () => [0.5, 0.5, 0.5] as const;

describe("rebuild time (founder: measure after an edit on the 15-storey model)", () => {
  it("prisms and merged meshes for 2584 elements build well inside a frame budget of edits", () => {
    const model = fifteenStoreys();
    buildMeshes(buildPrisms(model), grey); // warm up
    const times: number[] = [];
    for (let run = 0; run < 3; run++) {
      const start = performance.now();
      const meshes = buildMeshes(buildPrisms(model), grey);
      times.push(performance.now() - start);
      expect(meshes.reduce((n, m) => n + m.ranges.size, 0)).toBe(735 + 1260 + 540 + 49);
    }
    console.info(
      `3D rebuild, 15 storeys / 2584 elements: ${times.map((t) => t.toFixed(0)).join(", ")} ms`,
    );
    expect(Math.min(...times)).toBeLessThan(1000);
  });
});

describe("repaint time (step 2: colour changes never rebuild)", () => {
  it("repainting every element, then one hover change, on the 15-storey model", () => {
    const meshes = buildMeshes(buildPrisms(fifteenStoreys()), grey);
    const owner = owners(meshes);
    const ids = [...owner.keys()];
    const all: number[] = [];
    for (let run = 0; run < 3; run++) {
      const start = performance.now();
      for (const id of ids) {
        const mesh = owner.get(id);
        if (mesh) paint(mesh, id, [0.2, 0.6, 0.4]);
      }
      all.push(performance.now() - start);
    }
    const hovers: number[] = [];
    for (let run = 0; run < 3; run++) {
      const start = performance.now();
      for (const id of ids.slice(0, 2)) {
        const mesh = owner.get(id);
        if (mesh) paint(mesh, id, [1, 1, 1]);
      }
      hovers.push(performance.now() - start);
    }
    const one = Math.min(...hovers); // best of 3 (founder)
    console.info(
      `3D repaint, 15 storeys: all ${all.map((t) => t.toFixed(1)).join(", ")} ms; hover ${one.toFixed(2)} ms`,
    );
    expect(Math.min(...all)).toBeLessThan(100);
    expect(one).toBeLessThan(5);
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
    const changes: number[] = [];
    for (const [from, to] of [
      ["S1", "S2"],
      ["S2", "S1"],
      ["S1", "S2"],
    ] as const) {
      const start = performance.now();
      markCurrentStorey(edges, from, to);
      changes.push(performance.now() - start);
    }
    const took = Math.min(...changes); // best of 3 (founder)
    console.info(`3D current-storey edges change: ${took.toFixed(2)} ms`);
    expect(took).toBeLessThan(20);
  });
});
