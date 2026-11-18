import { describe, expect, it } from "vitest";
import { elementLabel, insideOutline, placementAt } from "./placement";
import type { SnapResult } from "./snapping";

function snapped(kind: SnapResult["kind"], node_id?: string): SnapResult {
  return {
    kind,
    point: { x_mm: 3000, y_mm: 4500 },
    screen: { x: 0, y: 0 },
    label: "",
    source: node_id === undefined ? { lines: [] } : { lines: [], element_id: "B1", node_id },
  };
}

describe("placement", () => {
  it("columns take an intersection, a beam end or a grid line, not a beam middle", () => {
    expect(placementAt("column", snapped("intersection"))).toEqual({ x_mm: 3000, y_mm: 4500 });
    expect(placementAt("column", snapped("line"))).toEqual({ x_mm: 3000, y_mm: 4500 });
    expect(placementAt("column", snapped("endpoint", "N7"))).toEqual({ node: "N7" });
    expect(placementAt("column", snapped("midpoint"))).toBeNull();
    expect(placementAt("column", null)).toBeNull();
  });

  it("beams take any snap; the select tool places nothing", () => {
    expect(placementAt("beam", snapped("midpoint"))).toEqual({ x_mm: 3000, y_mm: 4500 });
    expect(placementAt("beam", snapped("endpoint", "N2"))).toEqual({ node: "N2" });
    expect(placementAt("select", snapped("intersection"))).toBeNull();
  });

  it("labels gain the status glyph only once designed", () => {
    expect(elementLabel({ label_text: "C1", status: "not_designed" })).toBe("C1");
    expect(elementLabel({ label_text: "C1", status: "pass" })).toBe("C1 ✓");
    expect(elementLabel({ label_text: "B2", status: "fail" })).toBe("B2 ✗");
    expect(elementLabel({ label_text: "B2", status: "out_of_date" })).toBe("B2 ⟳");
    expect(elementLabel({ label_text: "B2", status: "override_fail" })).toBe("B2 ✗");
  });

  it("finds points inside a turned outline", () => {
    // 300 × 500 column turned 30° about the origin (engine outline, rounded).
    const outline = [
      { x_mm: -4.904, y_mm: -291.506 },
      { x_mm: 254.904, y_mm: -141.506 },
      { x_mm: 4.904, y_mm: 291.506 },
      { x_mm: -254.904, y_mm: 141.506 },
    ];
    expect(insideOutline({ x_mm: 0, y_mm: 0 }, outline)).toBe(true);
    expect(insideOutline({ x_mm: 200, y_mm: -200 }, outline)).toBe(false); // in the box, off the turned shape
    expect(insideOutline({ x_mm: 150, y_mm: -100 }, outline)).toBe(true);
  });
});
