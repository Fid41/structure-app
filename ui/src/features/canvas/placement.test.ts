import { describe, expect, it } from "vitest";
import { PLACEMENT_STEPS, stateAfter } from "../../test/fakeGridsEngine";
import {
  elementAt,
  elementLabel,
  freeEnd,
  insideOutline,
  panelAt,
  placementAt,
  samePlace,
  storeyPlans,
  typedLength,
  wallSegments,
} from "./placement";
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

/** The engine view after a recorded step (placement-session.json). */
const viewAfter = (name: string) => stateAfter(name, PLACEMENT_STEPS).view;

describe("slabs and walls (spec 10 step 3b)", () => {
  it("wall tool and slab tool: walls take any snap, the slab tool places by panel", () => {
    expect(placementAt("wall", snapped("midpoint"))).toEqual({ x_mm: 3000, y_mm: 4500 });
    expect(placementAt("wall", snapped("endpoint", "N3"))).toEqual({ node: "N3" });
    expect(placementAt("slab", snapped("intersection"))).toBeNull();
    expect(samePlace({ node: "N1" }, { node: "N1" })).toBe(true);
    expect(samePlace({ x_mm: 0, y_mm: 0 }, { x_mm: 0, y_mm: 1 })).toBe(false);
  });

  it("wall segments snap at each segment with the engine's nodes", () => {
    const view = viewAfter("wall-core");
    expect(wallSegments(view.walls)).toEqual([
      {
        id: "W1",
        start: { x_mm: 12000, y_mm: 4500 },
        end: { x_mm: 6000, y_mm: 4500 },
        start_node: view.walls[0]?.nodes[0],
        end_node: view.walls[0]?.nodes[1],
      },
      {
        id: "W1",
        start: { x_mm: 6000, y_mm: 4500 },
        end: { x_mm: 6000, y_mm: 0 },
        start_node: view.walls[0]?.nodes[1],
        end_node: view.walls[0]?.nodes[2],
      },
    ]);
  });

  it("the panel under a point; the slab is picked under walls and beams", () => {
    const plans = storeyPlans(viewAfter("slab-bc"), "S1");
    expect(panelAt({ x_mm: 9000, y_mm: 2000 }, plans.panels)?.slab_id).toBe("S1");
    expect(panelAt({ x_mm: 3000, y_mm: 2000 }, plans.panels)).toBeNull();
    expect(elementAt({ x_mm: 9000, y_mm: 2000 }, plans)).toBe("S1");
    expect(elementAt({ x_mm: 6000, y_mm: 2000 }, plans)).toBe("W1"); // wall over the slab
    expect(elementAt({ x_mm: 9000, y_mm: 0 }, plans)).toBe("B2"); // beam over the slab
    expect(storeyPlans(viewAfter("slab-bc"), "S2").slabs).toEqual([]);
    expect(storeyPlans(viewAfter("slab-bc"), "S2").walls.map((w) => w.id)).toEqual(["W1"]);
  });

  it("the innermost of nested panels is picked", () => {
    const square = (a: number, b: number) => [
      { x_mm: a, y_mm: a },
      { x_mm: b, y_mm: a },
      { x_mm: b, y_mm: b },
      { x_mm: a, y_mm: b },
    ];
    const outer = { ...viewAfter("slab-bc").panels[0], key: "S1:1", polygon: square(0, 9000) };
    const inner = { ...outer, key: "S1:2", polygon: square(3000, 6000) };
    expect(panelAt({ x_mm: 4000, y_mm: 4000 }, [outer, inner] as never)?.key).toBe("S1:2");
    expect(panelAt({ x_mm: 1000, y_mm: 1000 }, [outer, inner] as never)?.key).toBe("S1:1");
  });
});
