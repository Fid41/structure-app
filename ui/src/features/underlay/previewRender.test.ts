import { describe, expect, it } from "vitest";
import {
  blitCache,
  cacheSize,
  fitBounds,
  renderLayers,
  toGeometry,
  toScreen,
  zoomAbout,
  type PreviewContext,
} from "./previewRender";

/** Records the 2D context calls. */
function fakeContext() {
  const calls: unknown[][] = [];
  const ctx: PreviewContext & { calls: unknown[][] } = {
    calls,
    lineWidth: 0,
    strokeStyle: "",
    setTransform: (...args) => calls.push(["setTransform", ...args]),
    clearRect: (...args) => calls.push(["clearRect", ...args]),
    stroke: (path) => calls.push(["stroke", path]),
    drawImage: (_image, x, y) => calls.push(["drawImage", x, y]),
  };
  return ctx;
}
const path = (name: string) => name as unknown as Path2D;

describe("cacheSize", () => {
  it("is the preview's screen area times the pixel ratio, whatever the drawing's extent", () => {
    expect(cacheSize({ width: 400, height: 256 }, 1.5)).toEqual({ width: 600, height: 384 });
    expect(cacheSize({ width: 0, height: 0 }, 2)).toEqual({ width: 1, height: 1 });
  });
});

describe("renderLayers", () => {
  it("strokes only the visible layers at the view's transform, 1 CSS px wide", () => {
    const ctx = fakeContext();
    const paths = new Map([
      [0, path("walls")],
      [1, path("doors")],
      [2, path("hidden")],
    ]);
    const view = { scale: 0.01, tx: 16, ty: 240 };
    const drawn = renderLayers(
      ctx,
      { width: 800, height: 512 },
      view,
      2,
      paths,
      new Set([0, 1]),
      "grey",
    );
    expect(drawn).toBe(2);
    expect(ctx.calls).toEqual([
      ["setTransform", 1, 0, 0, 1, 0, 0],
      ["clearRect", 0, 0, 800, 512],
      ["setTransform", 0.02, 0, 0, -0.02, 32, 480],
      ["stroke", "walls"],
      ["stroke", "doors"],
    ]);
    expect(ctx.lineWidth).toBe(100);
    expect(ctx.strokeStyle).toBe("grey");
  });
});

describe("blitCache", () => {
  it("moves and scales the cached bitmap to the new view", () => {
    const ctx = fakeContext();
    const cached = { scale: 0.01, tx: 10, ty: 200 };
    const view = { scale: 0.02, tx: 30, ty: 150 };
    blitCache(
      ctx,
      { width: 400, height: 256 },
      "cache" as unknown as CanvasImageSource,
      cached,
      view,
      1,
    );
    expect(ctx.calls).toEqual([
      ["setTransform", 1, 0, 0, 1, 0, 0],
      ["clearRect", 0, 0, 400, 256],
      // r = 2: x' = 2x + (30 - 2·10), y' = 2y + (150 - 2·200)
      ["setTransform", 2, 0, 0, 2, 10, -250],
      ["drawImage", 0, 0],
    ]);
  });
});

describe("view mapping", () => {
  const view = { scale: 0.002, tx: 16, ty: 240 };

  it("toScreen and toGeometry are inverse, plan y up", () => {
    expect(toScreen(view, 10000, 5000)).toEqual({ x: 36, y: 230 });
    expect(toGeometry(view, 36, 230)).toEqual({ x: 10000, y: 5000 });
  });

  it("zoom keeps the point under the cursor in place", () => {
    const zoomed = zoomAbout(view, 100, 120, 1.15);
    const before = toGeometry(view, 100, 120);
    const after = toGeometry(zoomed, 100, 120);
    expect(after.x).toBeCloseTo(before.x, 9);
    expect(after.y).toBeCloseTo(before.y, 9);
    expect(zoomed.scale).toBeCloseTo(0.0023, 12);
  });

  it("fit centres the drawing inside the margin", () => {
    // 120 000 × 90 000 in 400 × 256 with 16 px margins: height governs, 224 / 90 000.
    const fitted = fitBounds(
      { minX: 0, minY: 0, maxX: 120000, maxY: 90000 },
      { width: 400, height: 256 },
      16,
    );
    expect(fitted.scale).toBeCloseTo(224 / 90000, 12);
    const low = toScreen(fitted, 0, 0);
    const high = toScreen(fitted, 120000, 90000);
    expect(low.y).toBeCloseTo(240, 9);
    expect(high.y).toBeCloseTo(16, 9);
    expect((low.x + high.x) / 2).toBeCloseTo(200, 9);
  });

  it("fit with no drawing or no size is the identity at the bottom edge", () => {
    expect(fitBounds(null, { width: 400, height: 256 }, 16)).toEqual({ scale: 1, tx: 0, ty: 256 });
    expect(fitBounds({ minX: 0, minY: 0, maxX: 1, maxY: 1 }, { width: 0, height: 0 }, 16)).toEqual({
      scale: 1,
      tx: 0,
      ty: 0,
    });
  });
});
