import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import {
  BUBBLE_GAP_px,
  BUBBLE_RADIUS_px,
  DIMENSION_FONT_px,
  DIMENSION_GAP_px,
  DIMENSION_ROW_PITCH_px,
  DIMENSION_TEXT_GAP_px,
  allGridShapes,
} from "./gridShapes";
import type { ViewTransform } from "./transform";

// Recorded engine views (engine/tests/api/test_ui_fixture_plan_view.py): G1 orthogonal
// A 0, B 6000, C 12000 / 1 0, 2 4500; G2 skewed 30° at (20000, 0), P Q R / 10 11.
const GRIDS = plan.grids_mm as GridsStoreysView;
const T: ViewTransform = { scale: 0.01, tx: 100, ty: 500 };
const CENTRE_px = BUBBLE_GAP_px + BUBBLE_RADIUS_px; // 15
const ROW0_px = BUBBLE_GAP_px + 2 * BUBBLE_RADIUS_px + DIMENSION_GAP_px; // 38

describe("grid shapes", () => {
  const shapes = allGridShapes(GRIDS, T);

  it("draws every line from the engine's world ends", () => {
    expect(shapes.lines.map((l) => l.key)).toEqual([
      "G1.A",
      "G1.B",
      "G1.C",
      "G1.1",
      "G1.2",
      "G2.P",
      "G2.Q",
      "G2.R",
      "G2.10",
      "G2.11",
    ]);
    // A: (0, -1500) to (0, 6000) mm → (100, 515) to (100, 440) px
    expect(shapes.lines[0]?.points).toEqual([100, 515, 100, 440]);
    // 1: (-1500, 0) to (13500, 0) mm → (85, 500) to (235, 500) px
    expect(shapes.lines[3]?.points).toEqual([85, 500, 235, 500]);
  });

  it("puts a labelled bubble beyond both ends of every line", () => {
    expect(shapes.bubbles).toHaveLength(20);
    const a = shapes.bubbles.filter((b) => b.label === "A").map((b) => b.centre);
    expect(a).toEqual([
      { x: 100, y: 515 + CENTRE_px },
      { x: 100, y: 440 - CENTRE_px },
    ]);
    const one = shapes.bubbles.filter((b) => b.label === "1").map((b) => b.centre);
    expect(one).toEqual([
      { x: 85 - CENTRE_px, y: 500 },
      { x: 235 + CENTRE_px, y: 500 },
    ]);
  });

  it("keeps bubbles the same size and distance on screen at any zoom", () => {
    const zoomed = allGridShapes(GRIDS, { scale: 0.04, tx: 100, ty: 500 });
    const line = zoomed.lines[0]?.points ?? [];
    const bubble = zoomed.bubbles[0]?.centre;
    expect(bubble).toEqual({ x: 100, y: (line[1] ?? 0) + CENTRE_px });
  });

  it("places the bay chain and the overall dimension outside the bubbles", () => {
    const rows = shapes.dimensions.filter((d) => d.key.startsWith("G1.x"));
    expect(rows.map((d) => d.key)).toEqual(["G1.x.bays", "G1.x.overall"]);
    const [bays, overall] = rows;
    const y0 = 515 + ROW0_px;
    expect(bays?.points).toEqual([100, y0, 220, y0]);
    expect(overall?.points).toEqual([
      100,
      y0 + DIMENSION_ROW_PITCH_px,
      220,
      y0 + DIMENSION_ROW_PITCH_px,
    ]);
    expect(bays?.ticks).toHaveLength(3);
    const textY = y0 + DIMENSION_TEXT_GAP_px + DIMENSION_FONT_px / 2;
    expect(bays?.texts).toEqual([
      { key: "G1.x.bays.0", at: { x: 130, y: textY }, text: "6000", rotation: 0, width: 60 },
      { key: "G1.x.bays.1", at: { x: 190, y: textY }, text: "6000", rotation: 0, width: 60 },
    ]);
    expect(overall?.texts.map((t) => t.text)).toEqual(["12000"]);
  });

  it("puts the y chain on the left with text reading upward", () => {
    const y = shapes.dimensions.find((d) => d.key === "G1.y.bays");
    expect(y?.points).toEqual([85 - ROW0_px, 500, 85 - ROW0_px, 455]);
    expect(y?.texts.map((t) => [t.text, t.rotation])).toEqual([["4500", -90]]);
    expect(shapes.dimensions.find((d) => d.key === "G1.y.overall")).toBeUndefined();
  });

  it("turns skewed dimension text with the grid", () => {
    const rotations = shapes.dimensions
      .filter((d) => d.key.startsWith("G2"))
      .map((d) => [d.key, d.texts.map((t) => t.text), d.texts[0]?.rotation]);
    expect(rotations).toEqual([
      ["G2.x.bays", ["5000", "5000"], -30],
      ["G2.x.overall", ["10000"], -30],
      ["G2.y.bays", ["4000"], 60],
    ]);
  });

  it("skips hidden grids and flags the selected grid (model tree, unit 3.5c)", () => {
    const hidden = allGridShapes(plan.g2_hidden_m as GridsStoreysView, T, ["G1"]);
    expect(new Set(hidden.lines.map((l) => l.key.split(".")[0]))).toEqual(new Set(["G1"]));
    expect(hidden.dimensions.every((d) => d.key.startsWith("G1"))).toBe(true);
    expect(hidden.lines.every((l) => l.selected)).toBe(true);
    expect(hidden.bubbles.every((b) => b.selected)).toBe(true);
    const none = allGridShapes(GRIDS, T, ["G2"]);
    expect(none.lines.filter((l) => l.selected).map((l) => l.key)).toEqual([
      "G2.P",
      "G2.Q",
      "G2.R",
      "G2.10",
      "G2.11",
    ]);
    expect(allGridShapes(GRIDS, T).lines.some((l) => l.selected)).toBe(false);
  });

  it("draws nothing without grids", () => {
    expect(allGridShapes(plan.empty as GridsStoreysView, T)).toEqual({
      lines: [],
      bubbles: [],
      dimensions: [],
    });
    expect(allGridShapes(null, T).lines).toEqual([]);
  });
});
