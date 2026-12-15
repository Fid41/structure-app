// Spec 13 step 2, the parts that need no WebGL: the storey filter (columns and walls cut to the
// shown storeys, foundations only with the lowest), the storey a click is on (founder: from the
// hit point's height), picking and selection, the colours and the repaint of only the elements
// that changed.
import type { BufferAttribute } from "three";
import { beforeEach, describe, expect, it } from "vitest";
import { useEditorStore } from "../editor/editorStore";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { useSelectionStore } from "../selection/selectionStore";
import { baseColour, lookOf, owners, paint, HOVER_TINT, type Palette } from "./colours";
import { buildMeshes } from "./meshBuilder";
import { applyPick, elementAt, hoverText, isClick } from "./pick";
import { buildPrisms, storeyAt, type Prism } from "./sceneGeometry";

type P = { x_mm: number; y_mm: number };
const square = (x: number, y: number, half: number): P[] => [
  { x_mm: x - half, y_mm: y - half },
  { x_mm: x + half, y_mm: y - half },
  { x_mm: x + half, y_mm: y + half },
  { x_mm: x - half, y_mm: y + half },
];

/** Three 3 m storeys; C1 runs through all three onto F1 (top −1000), B1 sits on S3. */
const view = {
  storeys: [
    { id: "S1", name: "Ground", bottom_mm: 0, top_mm: 3000 },
    { id: "S2", name: "First", bottom_mm: 3000, top_mm: 6000 },
    { id: "S3", name: "Second", bottom_mm: 6000, top_mm: 9000 },
  ],
  grids: [],
  columns: [
    { id: "C1", storey_ids: ["S1", "S2", "S3"], outline: square(0, 0, 115), status: "pass" },
  ],
  walls: [{ id: "W1", storey_ids: ["S2", "S3"], outlines: [square(5000, 0, 100)], status: "fail" }],
  beams: [
    { id: "B1", storey_id: "S3", h_mm: 450, outline: square(3000, 0, 115), status: "out_of_date" },
  ],
  slabs: [
    {
      id: "S7",
      storey_id: "S1",
      thickness_mm: 150,
      polygon: square(3000, 2000, 1500),
      status: "not_designed",
    },
  ],
  foundations: [
    {
      id: "F1",
      supports: ["C1"],
      outlines: [square(0, 0, 615)],
      bottom_mm: -1500,
      top_mm: -1000,
      outline_tops_mm: [-1000],
      depth_assumed: true,
      status: "not_designed",
    },
  ],
} as unknown as ModelView;

const levels = (prisms: Prism[]) =>
  Object.fromEntries(prisms.map((p) => [p.id, [p.bottom_mm, p.top_mm, p.storey_ids.join(",")]]));

describe("storey filter", () => {
  it("prisms carry their element's status and storeys", () => {
    const byId = new Map(buildPrisms(view).map((p) => [p.id, p]));
    expect(byId.get("C1")).toMatchObject({ status: "pass", storey_ids: ["S1", "S2", "S3"] });
    expect(byId.get("B1")).toMatchObject({ status: "out_of_date", storey_ids: ["S3"] });
    expect(byId.get("F1")).toMatchObject({ status: "not_designed", storey_ids: [] });
  });

  it("one storey: columns and walls cut to it; elements of other storeys and foundations gone", () => {
    expect(levels(buildPrisms(view, { from: "S2", to: "S2" }))).toEqual({
      C1: [3000, 6000, "S2"],
      W1: [3000, 6000, "S2"],
    });
  });

  it("a range from the lowest keeps the footing extension and the foundations", () => {
    expect(levels(buildPrisms(view, { from: "S1", to: "S2" }))).toEqual({
      C1: [-1000, 6000, "S1,S2"],
      W1: [3000, 6000, "S2"],
      S7: [2850, 3000, "S1"],
      F1: [-1500, -1000, ""],
    });
  });

  it("from and to either way round; an unknown storey shows everything", () => {
    expect(levels(buildPrisms(view, { from: "S3", to: "S2" }))).toEqual(
      levels(buildPrisms(view, { from: "S2", to: "S3" })),
    );
    expect(buildPrisms(view, { from: "S9", to: "S2" })).toHaveLength(buildPrisms(view).length);
  });
});

describe("storey from the hit point's height (founder)", () => {
  const prism = (id: string) => {
    const p = buildPrisms(view).find((q) => q.id === id);
    if (!p) throw new Error(id);
    return p;
  };

  it("a 3-storey column clicked at its top part is on the top storey", () => {
    expect(storeyAt(view, prism("C1"), 7500)).toBe("S3");
    expect(storeyAt(view, prism("C1"), 4500)).toBe("S2");
    expect(storeyAt(view, prism("C1"), 1000)).toBe("S1");
  });

  it("a level between storeys is the upper one; the top keeps the top; the footing run is the first", () => {
    expect(storeyAt(view, prism("C1"), 6000)).toBe("S3");
    expect(storeyAt(view, prism("C1"), 9000)).toBe("S3");
    expect(storeyAt(view, prism("C1"), -500)).toBe("S1");
  });

  it("a beam's top face (its storey's top level) stays on its storey; a foundation → the lowest", () => {
    expect(storeyAt(view, prism("B1"), 9000)).toBe("S3");
    expect(storeyAt(view, prism("F1"), -1200)).toBe("S1");
  });
});

describe("picking", () => {
  beforeEach(() => {
    useSelectionStore.getState().clear();
    useEditorStore.getState().reset();
  });

  it("a click on the top part of C1 selects it and makes the top storey current", () => {
    const c1 = buildPrisms(view).find((p) => p.id === "C1");
    if (!c1) throw new Error("C1");
    applyPick(view, { prism: c1, z_mm: 8000 }, false);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1"]);
    expect(useEditorStore.getState().currentStoreyId).toBe("S3");
  });

  it("Shift adds and removes; a click on nothing clears, Shift on nothing keeps", () => {
    const [c1, w1] = buildPrisms(view);
    if (!c1 || !w1) throw new Error("prisms");
    applyPick(view, { prism: c1, z_mm: 100 }, false);
    applyPick(view, { prism: w1, z_mm: 4000 }, true);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1", "element:W1"]);
    applyPick(view, { prism: c1, z_mm: 100 }, true);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:W1"]);
    applyPick(view, null, true);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:W1"]);
    applyPick(view, null, false);
    expect(useSelectionStore.getState().selectedIds).toEqual([]);
  });

  it("a click is ≤ 4 px of travel, so an orbit drag never selects", () => {
    expect(isClick({ x: 10, y: 10 }, { x: 14, y: 10 })).toBe(true);
    expect(isClick({ x: 10, y: 10 }, { x: 14, y: 10.5 })).toBe(false);
    expect(isClick(null, { x: 0, y: 0 })).toBe(false);
  });

  it("each triangle maps to its element, ghosted foundations too", () => {
    const meshes = buildMeshes(buildPrisms(view), () => [0, 0, 0]);
    const ghost = meshes.find((m) => m.key === "foundation-ghost");
    const columns = meshes.find((m) => m.key === "column");
    if (!ghost || !columns) throw new Error("meshes");
    expect(elementAt(ghost, 0)).toBe("F1");
    expect(elementAt(columns, 11)).toBe("C1");
    expect(elementAt(columns, 12)).toBeNull();
    expect(elementAt(columns, undefined)).toBeNull();
  });

  it("the hover label gives the id, type, glyph and word", () => {
    expect(hoverText({ id: "B12", kind: "beam", status: "not_designed" })).toBe(
      "B12 · Beam · – Not designed",
    );
    expect(hoverText({ id: "C3", kind: "column", status: "override_fail" })).toBe(
      "C3 · Column · ✗ Override fail",
    );
  });
});

const palette: Palette = {
  status: {
    pass: [0, 1, 0],
    fail: [1, 0, 0],
    out_of_date: [1, 0.6, 0],
    not_designed: [0.5, 0.5, 0.5],
    override_fail: [1, 0, 0],
  },
  type: {
    column: [0.2, 0.2, 0.2],
    beam: [0.3, 0.3, 0.3],
    slab: [0.7, 0.7, 0.7],
    wall: [0.4, 0.4, 0.4],
    foundation: [0.6, 0.6, 0.6],
  },
  accent: [0, 0.45, 0.45],
};

describe("colours", () => {
  it("by status or by type; override fail is plain fail red", () => {
    expect(baseColour({ kind: "beam", status: "pass" }, "status", palette)).toEqual([0, 1, 0]);
    expect(baseColour({ kind: "beam", status: "pass" }, "type", palette)).toEqual([0.3, 0.3, 0.3]);
    expect(baseColour({ kind: "beam", status: "override_fail" }, "status", palette)).toEqual([
      1, 0, 0,
    ]);
  });

  it("hover lightens towards white; selection is the accent and wins over hover", () => {
    const base = [0.5, 0, 1] as const;
    expect(lookOf(base, { hovered: true, selected: false }, palette)).toEqual([
      0.5 + 0.5 * HOVER_TINT,
      HOVER_TINT,
      1,
    ]);
    expect(lookOf(base, { hovered: true, selected: true }, palette)).toEqual(palette.accent);
    expect(lookOf(base, { hovered: false, selected: false }, palette)).toBe(base);
  });

  it("paint writes only that element's vertices and flags the attribute", () => {
    const meshes = buildMeshes(buildPrisms(view), () => [0, 0, 0]);
    const owner = owners(meshes);
    const mesh = owner.get("W1");
    if (!mesh) throw new Error("W1");
    const colour = mesh.geometry.getAttribute("color") as BufferAttribute;
    const before = colour.version;
    paint(mesh, "W1", [1, 0.5, 0.25]);
    expect(colour.version).toBeGreaterThan(before);
    const [start = 0, count = 0] = mesh.ranges.get("W1")?.[0] ?? [];
    expect([colour.getX(start), colour.getY(start + count - 1), colour.getZ(start)]).toEqual([
      1, 0.5, 0.25,
    ]);
    expect(owner.get("C1") === mesh).toBe(false); // columns are another mesh: untouched
    expect(owner.get("C1")?.geometry.getAttribute("color").getX(0)).toBe(0);
  });
});
