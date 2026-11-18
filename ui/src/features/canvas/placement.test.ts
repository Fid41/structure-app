import { describe, expect, it } from "vitest";
import { elementLabel, freeEnd, insideOutline, placementAt, typedLength } from "./placement";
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

describe("free (cantilever) ends", () => {
  const start = {
    location: { x_mm: 6000, y_mm: 0 },
    point: { x_mm: 6000, y_mm: 0 },
    lines: [
      { grid_id: "G1", line_label: "B" },
      { grid_id: "G1", line_label: "1" },
    ],
  };
  const snapOn = (lines: { grid_id: string; line_label: string }[]) => ({
    kind: "line" as const,
    point: { x_mm: 8000, y_mm: 0 },
    screen: { x: 0, y: 0 },
    label: "",
    source: { lines },
  });

  it("reads only a plain number more than 0 as a length", () => {
    expect(["1500", " 1.5 ", "0.25", ".5", "2."].map(typedLength)).toEqual([
      1500, 1.5, 0.25, 0.5, 2,
    ]);
    expect(["", "0", "-5", "1,5", "abc", "1e3", "Infinity"].map(typedLength)).toEqual(
      Array(7).fill(null),
    );
  });

  it("runs along a grid line the start and the snap share, toward the snap", () => {
    expect(freeEnd(start, snapOn([{ grid_id: "G1", line_label: "1" }]), null, 1500)).toEqual({
      toward_x_mm: 8000,
      toward_y_mm: 0,
      length: 1500,
      along: { grid_id: "G1", label: "1" },
    });
  });

  it("goes toward the snap or cursor without a shared line; nothing without either", () => {
    expect(freeEnd(start, snapOn([{ grid_id: "G1", line_label: "2" }]), null, 1)).toEqual({
      toward_x_mm: 8000,
      toward_y_mm: 0,
      length: 1,
    });
    expect(freeEnd(start, null, { x_mm: 7000, y_mm: 300 }, 1)).toEqual({
      toward_x_mm: 7000,
      toward_y_mm: 300,
      length: 1,
    });
    expect(freeEnd(start, null, null, 1)).toBeNull();
  });
});
