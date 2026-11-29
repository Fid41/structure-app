// Plan label space (spec 14 step 2c follow-up): wrapped line counts, boxes, the first free
// place; and the loads layer placing a point load's value clear of labels or hiding it.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { components } from "../../api/generated/schema";
import { ELEMENT_LABEL_FONT_px, labelBoxes, type LabelItem } from "./ElementLayer";
import { centredBox, firstFree, overlaps, wrappedLines } from "./labelSpace";
import { LoadsLayer } from "./LoadsLayer";
import type { CanvasColours } from "./useCanvasColours";

const FONT = ELEMENT_LABEL_FONT_px;

describe("label space", () => {
  it("counts wrapped lines in an 80 px box", () => {
    expect(wrappedLines("C2", 80, FONT)).toBe(1);
    expect(wrappedLines("S1 150 two-way", 80, FONT)).toBe(2); // drawn as "S1 150 two-" / "way"
    expect(wrappedLines("S12 150 irregular (cant.)", 80, FONT)).toBe(3);
  });

  it("boxes turn with the text; overlap and the first free place", () => {
    expect(centredBox(100, 50, 40, 10)).toEqual({ x0: 80, y0: 45, x1: 120, y1: 55 });
    const turned = centredBox(100, 50, 40, 10, 90);
    expect([turned.x0, turned.y0, turned.x1, turned.y1].map((v) => Math.round(v))).toEqual([
      95, 30, 105, 70,
    ]);
    const a = { box: centredBox(0, 0, 10, 10) };
    const b = { box: centredBox(50, 0, 10, 10) };
    expect(overlaps(a.box, centredBox(4, 4, 10, 10))).toBe(true);
    expect(firstFree([a, b], [centredBox(0, 0, 4, 4)])).toBe(b);
    expect(firstFree([a, b], [centredBox(0, 0, 4, 4), centredBox(50, 0, 4, 4)])).toBeNull();
  });

  it("a marked label's box includes its status glyph", () => {
    const item = {
      name: "element-label",
      text: "C2",
      x: 100,
      y: 50,
      rotation: 0,
      plan: { id: "C2" },
    };
    const [plain] = labelBoxes([item as unknown as LabelItem], new Map());
    const [marked] = labelBoxes([item as unknown as LabelItem], new Map([["C2", "warning"]]));
    expect(plain && marked && marked.x0 < plain.x0).toBe(true);
  });
});

type LoadsPlan = components["schemas"]["LoadsPlanOut"];
const COLOURS = {
  accent: "#0b7373",
  grid: "#5c6670",
  text: "#14181c",
  background: "#f7f8fa",
} as unknown as CanvasColours;
const T = { scale: 0.05, tx: 100, ty: 500 }; // world (0, 0) → screen (100, 500)
const point = (id: string, x: number, y: number) => ({
  load_id: id,
  target_id: "C1",
  storey_id: "S1",
  load_type: "dead" as const,
  at: { x_mm: x, y_mm: y },
  text: "40.0 kN",
});

function layer(plan: LoadsPlan, labels: LabelItem[]) {
  return render(
    <LoadsLayer
      plan={plan}
      slabs={[]}
      storeyId="S1"
      filter="all"
      transform={T}
      colours={COLOURS}
      labels={labels}
      marks={new Map()}
    />,
  );
}
const label = (text: string, x: number, y: number) =>
  ({ name: "element-label", text, x, y, rotation: 0, plan: { id: text } }) as unknown as LabelItem;

describe("point load value placement", () => {
  it("moves the value off a label in its first place (upper left of the arrow)", () => {
    // arrow tail upper left is (82, 482); its value would sit centred at (82, 471)
    const { container } = layer({ slabs: [], beams: [], points: [point("L1", 0, 0)] }, [
      label("C1 label here", 82, 471),
    ]);
    const text = container.querySelector('[data-name="point-load-text"]');
    expect(text).not.toBeNull();
    // the upper right place: tail (118, 482), value top 482 - 11 - 5.5
    expect(Number(text?.getAttribute("data-x"))).toBeCloseTo(118);
  });

  const SHORT_RING = [
    label("XXXXXXXXXXXX", 82, 471),
    label("XXXXXXXXXXXX", 118, 471),
    label("XXXXXXXXXXXX", 118, 529),
    label("XXXXXXXXXXXX", 82, 529),
  ];

  it("takes the long arrow's ring when the short ring is taken", () => {
    const { container } = layer({ slabs: [], beams: [], points: [point("L1", 0, 0)] }, SHORT_RING);
    const text = container.querySelector('[data-name="point-load-text"]');
    expect(text).not.toBeNull();
    // long arrow upper left: tail (64, 464)
    expect(Number(text?.getAttribute("data-x"))).toBeCloseTo(64);
    // the shaft runs from the long tail onto the point (100, 500)
    const shaft = container.querySelector('[data-name="point-load"] [data-konva="Line"]');
    expect(JSON.parse(shaft?.getAttribute("data-points") ?? "[]")).toEqual([64, 464, 100, 500]);
  });

  it("hides the value when every place of both rings is taken; the arrow stays", () => {
    const blocking = [
      ...SHORT_RING,
      label("XXXXXXXXXXXX", 64, 453),
      label("XXXXXXXXXXXX", 136, 453),
      label("XXXXXXXXXXXX", 136, 547),
      label("XXXXXXXXXXXX", 64, 547),
    ];
    const { container } = layer({ slabs: [], beams: [], points: [point("L1", 0, 0)] }, blocking);
    expect(container.querySelector('[data-name="point-load-text"]')).toBeNull();
    expect(container.querySelector('[data-name="point-load"]')).not.toBeNull();
  });
});
