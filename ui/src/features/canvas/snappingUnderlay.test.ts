// Underlay snapping (spec 11 step 3b): vertices and the engine's centres of small closed
// shapes, ranked below element midpoints and above grid lines; a centre wins over vertices
// while the cursor is inside its shape; hidden layers never snap.
import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { prepareGeometry, type Geometry } from "../underlay/geometry";
import { placementAt } from "./placement";
import { snap, snapTargets, type UnderlaySnap } from "./snapping";
import { worldToScreen, type ViewTransform, type WorldPoint } from "./transform";

const GRIDS = plan.grids_mm as ModelView; // G1: A 0, B 6000, C 12000 / 1 0, 2 4500
// 0.05 px/mm: 1 px = 20 mm, so the 10 px tolerance is 200 mm.
const T: ViewTransform = { scale: 0.05, tx: 100, ty: 500 };
const at = (p: WorldPoint) => worldToScreen(T, p);
const path = () => ({ moveTo() {}, lineTo() {}, closePath() {} }) as unknown as Path2D;

/** A drawing in 0.1 mm stored units placed by `transform`: layer 0 A-COLS, 1 A-WALL. */
function underlay(
  geometry: Partial<Geometry>,
  transform = { a: 0.1, b: 0, c: 0, d: 0.1, e: 0, f: 0 },
  visible: number[] = [0, 1],
): UnderlaySnap {
  const full: Geometry = {
    format: 1,
    scale_mm: 0.1,
    layers: ["A-COLS", "A-WALL"],
    polylines: [],
    texts: [],
    centres: [],
    ...geometry,
  };
  return { prepared: prepareGeometry(full, path), transform, visible: new Set(visible) };
}

// A 230 × 230 column outline with its corner at world (−40 000, −40 000), far from the grids;
// the engine's centre at (1150, 1150) stored = (−39 885, −39 885) mm.
const SQUARE = underlay(
  {
    polylines: [[0, 1, 0, 0, 2300, 0, 2300, 2300, 0, 2300]],
    centres: [[0, 1150, 1150, 0, 0, 2300, 2300]],
  },
  { a: 0.1, b: 0, c: 0, d: 0.1, e: -40000, f: -40000 },
);

describe("underlay centres", () => {
  it("a 230 × 230 square snaps to its centre with the cursor inside it", () => {
    // 30 mm in from the corner: the corner is 2.1 px away, the centre 6.0 px.
    const result = snap(at({ x_mm: -39970, y_mm: -39970 }), T, snapTargets(GRIDS, [], SQUARE));
    expect(result?.kind).toBe("underlay_centre");
    expect(result?.label).toBe("Underlay centre (A-COLS)");
    expect(result?.point).toEqual({ x_mm: -39885, y_mm: -39885 });
    expect(result?.source).toEqual({ lines: [] });
  });

  it("just outside the square the nearer corner wins", () => {
    // 30 mm outside the left edge: corner 2.1 px, centre 8.4 px (in range, not inside).
    const result = snap(at({ x_mm: -40030, y_mm: -39970 }), T, snapTargets(GRIDS, [], SQUARE));
    expect(result?.kind).toBe("underlay_vertex");
    expect(result?.label).toBe("Underlay vertex (A-COLS)");
    expect(result?.point).toEqual({ x_mm: -40000, y_mm: -40000 });
  });

  it("hidden layers give neither vertices nor centres", () => {
    const hidden = { ...SQUARE, visible: new Set([1]) };
    expect(snap(at({ x_mm: -39970, y_mm: -39970 }), T, snapTargets(GRIDS, [], hidden))).toBeNull();
  });
});

describe("underlay rank", () => {
  it("an underlay vertex wins over a nearer-ranked-lower grid line", () => {
    // Vertex at world (100, 2000) mm; grid line A (x = 0) is 5 px away.
    const u = underlay({ polylines: [[1, 0, 1000, 20000, 5000, 20000]] });
    const result = snap(at({ x_mm: 100, y_mm: 2000 }), T, snapTargets(GRIDS, [], u));
    expect(result?.label).toBe("Underlay vertex (A-WALL)");
    expect(result?.point).toEqual({ x_mm: 100, y_mm: 2000 });
  });

  it("a grid intersection and an element end win over an underlay vertex", () => {
    const u = underlay({ polylines: [[1, 0, 61000, 45000, 90500, 20000]] });
    // vertex at (6100, 4500): B/2 is 5 px away
    expect(snap(at({ x_mm: 6100, y_mm: 4500 }), T, snapTargets(GRIDS, [], u))?.label).toBe(
      "Intersection B/2",
    );
    // vertex at (9050, 2000); a beam ends at (9000, 2000)
    const beam = [{ id: "B9", start: { x_mm: 9000, y_mm: 2000 }, end: { x_mm: 9000, y_mm: 3500 } }];
    expect(snap(at({ x_mm: 9050, y_mm: 2000 }), T, snapTargets(GRIDS, beam, u))?.label).toBe(
      "Endpoint B9",
    );
  });

  it("follows the engine's transform (turned 90°, worked by hand)", () => {
    // stored (2300, 0) → world (−40 000 − 0.1 × 0, −40 000 + 0.1 × 2300) = (−40 000, −39 770)
    const turned = underlay(
      { polylines: [[0, 0, 0, 0, 2300, 0]] },
      { a: 0, b: 0.1, c: -0.1, d: 0, e: -40000, f: -40000 },
    );
    const result = snap(at({ x_mm: -40020, y_mm: -39760 }), T, snapTargets(GRIDS, [], turned));
    expect(result?.kind).toBe("underlay_vertex");
    expect(result?.point.x_mm).toBeCloseTo(-40000, 9);
    expect(result?.point.y_mm).toBeCloseTo(-39770, 9);
  });

  it("without the underlay (toggle off or Alt) nothing snaps there", () => {
    expect(snap(at({ x_mm: -39970, y_mm: -39970 }), T, snapTargets(GRIDS, []))).toBeNull();
  });

  it("columns, beams and walls place at an underlay point as a world point", () => {
    const result = snap(at({ x_mm: -39970, y_mm: -39970 }), T, snapTargets(GRIDS, [], SQUARE));
    for (const tool of ["column", "beam", "wall"] as const)
      expect(placementAt(tool, result)).toEqual({ x_mm: -39885, y_mm: -39885 });
  });
});
