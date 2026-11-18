import { describe, expect, it } from "vitest";
import {
  DEFAULT_EXTENT,
  MAX_SCALE_px_per_mm,
  MIN_SCALE_px_per_mm,
  clampScale,
  fitTo,
  offsetAlong,
  panBy,
  screenRotation,
  screenToWorld,
  worldToScreen,
  zoomAt,
  type ViewTransform,
} from "./transform";

const T: ViewTransform = { scale: 0.05, tx: 100, ty: 400 };

describe("screen transform", () => {
  it("maps world mm to screen px with plan y up", () => {
    expect(worldToScreen(T, { x_mm: 0, y_mm: 0 })).toEqual({ x: 100, y: 400 });
    expect(worldToScreen(T, { x_mm: 2000, y_mm: 1000 })).toEqual({ x: 200, y: 350 });
  });

  it("screenToWorld inverts worldToScreen", () => {
    const p = { x_mm: 12345.6, y_mm: -789.1 };
    const back = screenToWorld(T, worldToScreen(T, p));
    expect(back.x_mm).toBeCloseTo(p.x_mm, 9);
    expect(back.y_mm).toBeCloseTo(p.y_mm, 9);
  });

  it("pans by screen pixels", () => {
    expect(panBy(T, 30, -10)).toEqual({ scale: 0.05, tx: 130, ty: 390 });
  });

  it("zoom keeps the world point under the cursor fixed", () => {
    const at = { x: 321, y: 123 };
    const before = screenToWorld(T, at);
    const zoomed = zoomAt(T, at, 1.15);
    expect(zoomed.scale).toBeCloseTo(0.0575, 12);
    const after = screenToWorld(zoomed, at);
    expect(after.x_mm).toBeCloseTo(before.x_mm, 9);
    expect(after.y_mm).toBeCloseTo(before.y_mm, 9);
  });

  it("clamps the zoom", () => {
    expect(clampScale(10)).toBe(MAX_SCALE_px_per_mm);
    expect(clampScale(1e-6)).toBe(MIN_SCALE_px_per_mm);
    expect(zoomAt({ scale: MAX_SCALE_px_per_mm, tx: 0, ty: 0 }, { x: 0, y: 0 }, 2).scale).toBe(
      MAX_SCALE_px_per_mm,
    );
  });

  it("fit shows the extent centred with the margin clear", () => {
    const extent = { min_x_mm: -1500, min_y_mm: -1500, max_x_mm: 13500, max_y_mm: 6000 };
    const t = fitTo(extent, { width: 1000, height: 600 }, 50);
    // usable 900 × 500 px over 15000 × 7500 mm: width governs, 0.06 px/mm
    expect(t.scale).toBeCloseTo(0.06, 12);
    const low = worldToScreen(t, { x_mm: -1500, y_mm: -1500 });
    const high = worldToScreen(t, { x_mm: 13500, y_mm: 6000 });
    expect(low.x).toBeCloseTo(50, 9);
    expect(high.x).toBeCloseTo(950, 9);
    expect((low.y + high.y) / 2).toBeCloseTo(300, 9); // centred vertically
    expect(high.y).toBeGreaterThanOrEqual(50);
  });

  it("fit without an extent shows the default area", () => {
    const t = fitTo(null, { width: 800, height: 600 }, 0);
    expect(t).toEqual(fitTo(DEFAULT_EXTENT, { width: 800, height: 600 }, 0));
  });

  it("offsets along a plan direction on screen (y flipped)", () => {
    expect(offsetAlong({ x: 10, y: 10 }, { x: 0, y: 1 }, 5)).toEqual({ x: 10, y: 5 });
    expect(offsetAlong({ x: 10, y: 10 }, { x: -1, y: 0 }, 5)).toEqual({ x: 5, y: 10 });
  });

  it("turns plan angles (anticlockwise) into Konva rotations (clockwise)", () => {
    expect(screenRotation(0)).toBe(0);
    expect(screenRotation(30)).toBe(-30);
    expect(screenRotation(-60)).toBe(60);
    expect(screenRotation(90)).toBe(-90);
  });
});
