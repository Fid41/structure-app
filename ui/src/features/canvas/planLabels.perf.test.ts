// Plan label placement stays quick enough to run on every pan and zoom (plan-label cleanup):
// 500 labelled beams laid out in under 8 ms (median of 9 runs, this machine). It runs on
// every pan frame, so it is measured warm: the first runs, before the JavaScript engine has
// optimised the code, take 10-14 ms and are not timed (warm runs measured 2.5-3.5 ms).
import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { storeyPlans, type StoreyPlans } from "./placement";
import { placeLabels } from "./planLabels";

const WARM_UP_RUNS = 10;
const L1 = storeyPlans(plan.sample as ModelView, "L1");
const B1 = L1.beams[0];

function manyBeams(count: number): StoreyPlans {
  if (B1 === undefined) throw new Error("no B1");
  const beams = Array.from({ length: count }, (_, i) => {
    const dx = (i % 25) * 6500;
    const dy = Math.floor(i / 25) * 5000;
    const move = (p: { x_mm: number; y_mm: number }) => ({ x_mm: p.x_mm + dx, y_mm: p.y_mm + dy });
    return {
      ...B1,
      id: `DB${String(i + 1)}`,
      label_text: `DB${String(i + 1)}`,
      start: move(B1.start),
      end: move(B1.end),
      label_point: move(B1.label_point),
      outline: B1.outline.map(move),
    };
  });
  return { ...L1, beams, columns: [], walls: [], slabs: [], foundations: [] };
}

describe("plan label speed", () => {
  it("lays out 500 beam labels in under 8 ms", () => {
    const plans = manyBeams(500);
    const runs: number[] = [];
    const lay = () =>
      placeLabels(plans, { scale: 0.05, tx: 0, ty: 1000 }, true, new Set(), new Map());
    for (let i = 0; i < WARM_UP_RUNS; i++) lay();
    for (let i = 0; i < 9; i++) {
      const start = performance.now();
      const { labels } = lay();
      runs.push(performance.now() - start);
      expect(labels.length).toBe(500);
    }
    runs.sort((a, b) => a - b);
    expect(runs[4]).toBeLessThan(8);
  });
});
