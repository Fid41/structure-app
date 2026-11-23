import { describe, expect, it } from "vitest";
import { recorded, UNDERLAY_STEPS } from "../../test/fakeGridsEngine";
import { nearestVertex, prepareGeometry, type Geometry, type GeometryText } from "./geometry";
import { cachePlacement, drawTexts, MIN_TEXT_px, planMatrix, type TextContext } from "./planRender";
import { strokeLayers, type PreviewContext } from "./previewRender";

const apply = (m: ReturnType<typeof planMatrix>, x: number, y: number) => ({
  x: m.a * x + m.c * y + m.e,
  y: m.b * x + m.d * y + m.f,
});

describe("planMatrix", () => {
  it("is the plan transform after the engine's transform (worked by hand)", () => {
    // Engine: 0.1 mm per unit, turned 90° anticlockwise, base on (6000, 4500) mm.
    const u = { a: 0, b: 0.1, c: -0.1, d: 0, e: 6000, f: 4500 };
    const t = { scale: 0.05, tx: 100, ty: 400 };
    const m = planMatrix(t, u);
    // Stored (10 000, 0) → world (6000, 5500) mm → screen (100 + 300, 400 − 275).
    expect(apply(m, 10000, 0)).toEqual({ x: 400, y: 125 });
    // Stored (0, 20 000) → world (4000, 4500) mm → screen (300, 175).
    const p = apply(m, 0, 20000);
    expect(p.x).toBeCloseTo(300, 9);
    expect(p.y).toBeCloseTo(175, 9);
  });
});

describe("cachePlacement", () => {
  it("shows a cache rendered at one plan view where the plan now is", () => {
    const cached = { scale: 0.02, tx: 50, ty: 300 };
    const now = { scale: 0.05, tx: 10, ty: 360 };
    const dpr = 1.5;
    const at = cachePlacement(cached, now, dpr);
    // A world point: its device pixel in the cache, then the image's position and scale.
    const x_mm = 4000;
    const cachePixel = dpr * (cached.tx + cached.scale * x_mm);
    expect(at.x + at.scale * cachePixel).toBeCloseTo(now.tx + now.scale * x_mm, 9);
    const y_mm = 2500;
    const cachePixelY = dpr * (cached.ty - cached.scale * y_mm);
    expect(at.y + at.scale * cachePixelY).toBeCloseTo(now.ty - now.scale * y_mm, 9);
  });
});

describe("strokeLayers", () => {
  it("strokes hairlines (1 device px) under a turned underlay matrix", () => {
    const calls: unknown[][] = [];
    const ctx: PreviewContext = {
      lineWidth: 0,
      strokeStyle: "",
      setTransform: (...args) => calls.push(["setTransform", ...args]),
      clearRect: () => undefined,
      stroke: () => calls.push(["stroke"]),
      drawImage: () => undefined,
    };
    const m = { a: 0.003, b: -0.004, c: 0.004, d: 0.003, e: 10, f: 20 }; // scale 0.005
    strokeLayers(
      ctx,
      { width: 10, height: 10 },
      m,
      2,
      [
        {
          layer: 0,
          path: {} as Path2D,
          box: { minX: -1e9, minY: -1e9, maxX: 1e9, maxY: 1e9 },
          max_size: 1e6,
        },
      ],
      new Set([0]),
      "g",
    );
    expect(calls[1]).toEqual(["setTransform", 0.006, -0.008, 0.008, 0.006, 20, 40]);
    expect(ctx.lineWidth).toBeCloseTo(100, 9); // 1 / (0.005 × dpr 2)
  });
});

function fakeTextContext() {
  const drawn: { text: string; transform: number[]; font: string }[] = [];
  let transform: number[] = [];
  const ctx: TextContext & { drawn: typeof drawn } = {
    drawn,
    font: "",
    fillStyle: "",
    textBaseline: "top",
    setTransform: (...args) => {
      transform = args;
    },
    fillText: (text) => drawn.push({ text, transform, font: ctx.font }),
  };
  return ctx;
}

const text = (over: Partial<GeometryText> = {}): GeometryText => ({
  layer: 2,
  x: 20000,
  y: 30000,
  height: 2500,
  rotation_deg: 0,
  text: "LIVING",
  ...over,
});
const PIXELS = { width: 1600, height: 1200 }; // device px (the cache), 800 × 600 CSS px at 2×
// Plan at 0.05 px/mm with the engine's 0.1 mm per unit: 0.005 CSS px per stored unit.
const M = planMatrix({ scale: 0.05, tx: 0, ty: 600 }, { a: 0.1, b: 0, c: 0, d: 0.1, e: 0, f: 0 });

describe("drawTexts", () => {
  it("draws upright at screen resolution: font in device px, baseline at the insertion", () => {
    const ctx = fakeTextContext();
    const drawn = drawTexts(ctx, PIXELS, M, 2, [text()], new Set([2]), "grey", "Inter");
    expect(drawn).toBe(1);
    // height 2500 × 0.005 = 12.5 CSS px = 25 device px; at (100, 450) CSS px.
    const [only] = ctx.drawn;
    expect(only?.text).toBe("LIVING");
    expect(parseFloat(only?.font ?? "")).toBeCloseTo(25, 9);
    expect(only?.font.endsWith("px Inter")).toBe(true);
    [1, 0, 0, 1, 200, 900].forEach((v, k) => expect(only?.transform[k]).toBeCloseTo(v, 9));
    expect(ctx.fillStyle).toBe("grey");
    expect(ctx.textBaseline).toBe("alphabetic");
  });

  it("turns with the text's rotation (90°: reads upwards on screen)", () => {
    const ctx = fakeTextContext();
    drawTexts(ctx, PIXELS, M, 1, [text({ rotation_deg: 90 })], new Set([2]), "grey", "Inter");
    const [a, b, c, d] = ctx.drawn[0]?.transform ?? [];
    // along the text = screen up (0, −1); glyph "down" = screen right... (1, 0)
    expect(a).toBeCloseTo(0, 9);
    expect(b).toBeCloseTo(-1, 9);
    expect(c).toBeCloseTo(1, 9);
    expect(d).toBeCloseTo(0, 9);
  });

  it(`skips texts under ${MIN_TEXT_px} px on screen, on hidden layers or far off screen`, () => {
    const ctx = fakeTextContext();
    const texts = [
      text({ height: 799, text: "small" }), // 3.995 px
      text({ height: 800, text: "edge" }), // 4 px: drawn
      text({ layer: 1, text: "hidden layer" }),
      text({ x: 10_000_000, text: "far away" }),
    ];
    expect(drawTexts(ctx, PIXELS, M, 1, texts, new Set([2]), "grey", "Inter")).toBe(1);
    expect(ctx.drawn.map((d) => d.text)).toEqual(["edge"]);
  });
});

describe("texts are never in the snap index", () => {
  it("a click on a text's insertion point finds no vertex there", () => {
    const geometry: Geometry = {
      format: 1,
      scale_mm: 0.1,
      layers: ["A-TEXT"],
      polylines: [[0, 0, 0, 0, 1000, 0]],
      texts: [[0, 50000, 50000, 2500, 0, "ROOM"]],
      centres: [],
    };
    const prepared = prepareGeometry(
      geometry,
      () => ({ moveTo() {}, lineTo() {} }) as unknown as Path2D,
    );
    expect(prepared.texts).toHaveLength(1);
    expect(nearestVertex(prepared.index, { x: 50000, y: 50000 }, 1000)).toBeNull();
    expect(nearestVertex(prepared.index, { x: 990, y: 0 }, 100)).toEqual({
      x: 1000,
      y: 0,
      layer: 0,
    });
  });

  it("the recorded plan's text is read but not indexed", () => {
    const geometry = recorded("drawing-geometry", UNDERLAY_STEPS).response as Geometry;
    const prepared = prepareGeometry(
      geometry,
      () => ({ moveTo() {}, lineTo() {}, closePath() {} }) as unknown as Path2D,
    );
    expect(prepared.texts).toEqual([text()]);
    expect(nearestVertex(prepared.index, { x: 20000, y: 30000 }, 2000)).toBeNull();
  });
});
