import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { SNAP_TOLERANCE_px, closestOnSegment, snap, snapTargets } from "./snapping";
import { worldToScreen, type ViewTransform, type WorldPoint } from "./transform";

// Recorded engine views (engine/tests/api/test_ui_fixture_plan_view.py): G1 orthogonal
// A 0, B 6000, C 12000 / 1 0, 2 4500 (lines drawn with a 1500 mm overhang); G2 skewed 30°
// at (20000, 0), P Q R / 10 11.
const GRIDS = plan.grids_mm as GridsStoreysView;
const G2_HIDDEN = plan.g2_hidden_m as GridsStoreysView;
// 0.05 px/mm: 1 px = 20 mm, so the 10 px tolerance is 200 mm.
const T: ViewTransform = { scale: 0.05, tx: 100, ty: 500 };
const at = (p: WorldPoint, t: ViewTransform = T) => worldToScreen(t, p);
const TARGETS = snapTargets(GRIDS);

describe("snapping", () => {
  it("snaps to a grid intersection within the tolerance, with its source lines", () => {
    // (6100, 4560) is 116.6 mm = 5.8 px from B/2.
    const result = snap(at({ x_mm: 6100, y_mm: 4560 }), T, TARGETS);
    expect(result?.kind).toBe("intersection");
    expect(result?.label).toBe("Intersection B/2");
    expect(result?.point).toEqual({ x_mm: 6000, y_mm: 4500 });
    expect(result?.screen).toEqual(at({ x_mm: 6000, y_mm: 4500 }));
    expect(result?.source.lines).toEqual([
      { grid_id: "G1", line_label: "B" },
      { grid_id: "G1", line_label: "2" },
    ]);
  });

  it("priority beats distance: an intersection in range wins over a nearer endpoint", () => {
    // A beam ending 150 mm (7.5 px) from B/2; the cursor right on its end.
    const targets = snapTargets(GRIDS, [
      { id: "B9", start: { x_mm: 6150, y_mm: 4500 }, end: { x_mm: 9000, y_mm: 4500 } },
    ]);
    expect(snap(at({ x_mm: 6150, y_mm: 4500 }), T, targets)?.label).toBe("Intersection B/2");
    // 250 mm (12.5 px) from B/2: out of range, so the endpoint wins over the grid line.
    const targets2 = snapTargets(GRIDS, [
      { id: "B9", start: { x_mm: 6250, y_mm: 4500 }, end: { x_mm: 9000, y_mm: 4500 } },
    ]);
    const result = snap(at({ x_mm: 6250, y_mm: 4500 }), T, targets2);
    expect(result?.kind).toBe("endpoint");
    expect(result?.label).toBe("Endpoint B9");
    expect(result?.source).toEqual({ lines: [], element_id: "B9" });
  });

  it("endpoints beat midpoints; the nearest endpoint wins", () => {
    // A 300 mm segment: start, middle and end are all within 10 px of the cursor.
    const short = snapTargets(null, [
      { id: "S1", start: { x_mm: 0, y_mm: 9000 }, end: { x_mm: 300, y_mm: 9000 } },
    ]);
    const result = snap(at({ x_mm: 140, y_mm: 9000 }), T, short);
    expect(result?.label).toBe("Endpoint S1");
    expect(result?.point).toEqual({ x_mm: 0, y_mm: 9000 }); // 140 mm vs 160 mm
    const long = snapTargets(null, [
      { id: "S1", start: { x_mm: 0, y_mm: 9000 }, end: { x_mm: 4000, y_mm: 9000 } },
    ]);
    expect(snap(at({ x_mm: 2050, y_mm: 9000 }), T, long)?.label).toBe("Midpoint S1");
    expect(snap(at({ x_mm: 2050, y_mm: 9000 }), T, long)?.point).toEqual({
      x_mm: 2000,
      y_mm: 9000,
    });
  });

  it("snaps onto a grid line at the closest point, within the drawn line", () => {
    const result = snap(at({ x_mm: 100, y_mm: 2000 }), T, TARGETS); // 100 mm = 5 px from A
    expect(result?.kind).toBe("line");
    expect(result?.label).toBe("On line A (G1)");
    expect(result?.point).toEqual({ x_mm: 0, y_mm: 2000 });
    expect(result?.source.lines).toEqual([{ grid_id: "G1", line_label: "A" }]);
    // Past the drawn end (y 6000): the end of the line, 158 mm = 7.9 px away.
    expect(snap(at({ x_mm: 50, y_mm: 6150 }), T, TARGETS)?.point).toEqual({ x_mm: 0, y_mm: 6000 });
    expect(snap(at({ x_mm: 50, y_mm: 6300 }), T, TARGETS)).toBeNull(); // 304 mm
  });

  it("the tolerance is in screen pixels, so it follows the zoom", () => {
    // 300 mm diagonally from B/2; 212 mm from lines B and 2.
    const cursor = { x_mm: 6212.132, y_mm: 4712.132 };
    expect(snap(at(cursor), T, TARGETS)).toBeNull(); // 15 px / 10.6 px at 0.05 px/mm
    const zoomedOut: ViewTransform = { scale: 0.02, tx: 100, ty: 500 }; // 6 px / 4.2 px
    expect(snap(at(cursor, zoomedOut), zoomedOut, TARGETS)?.label).toBe("Intersection B/2");
    expect(SNAP_TOLERANCE_px).toBe(10);
    expect(snap(at(cursor), T, TARGETS, 16)?.label).toBe("Intersection B/2");
  });

  it("skewed and cross-grid intersections land exactly on the engine's points", () => {
    const p10 = GRIDS.intersections.find((i) => i.label === "P/10");
    if (p10 === undefined) throw new Error("fixture has no P/10");
    const near = at(p10.point);
    const result = snap({ x: near.x + 3, y: near.y + 3 }, T, TARGETS);
    expect(result?.label).toBe("Intersection P/10");
    expect(result?.point).toEqual(p10.point);
    expect(result?.source.lines).toEqual([
      { grid_id: "G2", line_label: "P" },
      { grid_id: "G2", line_label: "10" },
    ]);
  });

  it("hidden grids give no snaps", () => {
    const hidden = snapTargets(G2_HIDDEN);
    expect(hidden.lines.every((l) => l.ref.grid_id === "G1")).toBe(true);
    expect(hidden.intersections.every((i) => i.sources.every((s) => s.grid_id === "G1"))).toBe(
      true,
    );
    const p10 = GRIDS.intersections.find((i) => i.label === "P/10");
    if (p10 === undefined) throw new Error("fixture has no P/10");
    expect(snap(at(p10.point), T, hidden)).toBeNull();
  });

  it("nothing within the tolerance: no snap", () => {
    expect(snap(at({ x_mm: 3000, y_mm: 2000 }), T, TARGETS)).toBeNull();
    expect(snap({ x: 0, y: 0 }, T, snapTargets(null))).toBeNull();
  });

  it("closest point on a segment, clamped; a zero-length segment is its point", () => {
    const a = { x_mm: 0, y_mm: 0 };
    const b = { x_mm: 1000, y_mm: 0 };
    expect(closestOnSegment({ x_mm: 400, y_mm: 300 }, a, b)).toEqual({ x_mm: 400, y_mm: 0 });
    expect(closestOnSegment({ x_mm: -50, y_mm: 10 }, a, b)).toEqual(a);
    expect(closestOnSegment({ x_mm: 2000, y_mm: 10 }, a, b)).toEqual(b);
    expect(closestOnSegment({ x_mm: 5, y_mm: 5 }, a, a)).toEqual(a);
  });
});
