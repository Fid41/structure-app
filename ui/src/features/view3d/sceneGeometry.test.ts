// The 3D scene's geometry (spec 13 step 1), worked by hand from small engine-shaped views,
// plus the merged meshes, the camera poses and the rebuild time on a 15-storey model.
import { describe, expect, it } from "vitest";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { cameraPose } from "./camera";
import { owners, paint } from "./colours";
import { buildMeshes } from "./meshBuilder";
import { buildPrisms, sceneBox, type Prism } from "./sceneGeometry";

type P = { x_mm: number; y_mm: number };
const square = (x: number, y: number, half: number): P[] => [
  { x_mm: x - half, y_mm: y - half },
  { x_mm: x + half, y_mm: y - half },
  { x_mm: x + half, y_mm: y + half },
  { x_mm: x - half, y_mm: y + half },
];

/** An engine-shaped view with only the fields the scene reads. */
function view(parts: Partial<Record<string, unknown[]>>): ModelView {
  return {
    storeys: [
      { id: "S1", bottom_mm: 0, top_mm: 3500 },
      { id: "S2", bottom_mm: 3500, top_mm: 6500 },
    ],
    grids: [],
    columns: [],
    beams: [],
    slabs: [],
    walls: [],
    foundations: [],
    ...parts,
  } as unknown as ModelView;
}

const only = (prisms: Prism[], id: string) => prisms.filter((p) => p.id === id);

describe("buildPrisms", () => {
  it("a column is as tall as its storeys: one storey, then two", () => {
    const prisms = buildPrisms(
      view({
        columns: [
          { id: "C1", storey_ids: ["S1"], outline: square(0, 0, 115) },
          { id: "C2", storey_ids: ["S1", "S2"], outline: square(6000, 0, 115) },
          { id: "C3", storey_ids: ["S2"], outline: square(0, 4500, 115) },
        ],
      }),
    );
    expect(only(prisms, "C1")[0]).toMatchObject({ bottom_mm: 0, top_mm: 3500, kind: "column" });
    expect(only(prisms, "C2")[0]).toMatchObject({ bottom_mm: 0, top_mm: 6500 });
    expect(only(prisms, "C3")[0]).toMatchObject({ bottom_mm: 3500, top_mm: 6500 });
  });

  it("beams and slabs hang from their storey's top: tops flush, depth h or thickness", () => {
    const prisms = buildPrisms(
      view({
        beams: [{ id: "B1", storey_id: "S1", h_mm: 450, outline: square(3000, 0, 115) }],
        slabs: [
          { id: "S1", storey_id: "S2", thickness_mm: 150, polygon: square(3000, 2250, 2000) },
          { id: "S9", storey_id: "S1", thickness_mm: 150, polygon: null }, // broken: not drawn
        ],
      }),
    );
    expect(only(prisms, "B1")[0]).toMatchObject({ bottom_mm: 3050, top_mm: 3500 });
    expect(only(prisms, "S1")[0]).toMatchObject({ bottom_mm: 6350, top_mm: 6500, kind: "slab" });
    expect(only(prisms, "S9")).toEqual([]);
  });

  it("outlines are the engine's: a 30° column is carried up unchanged", () => {
    // 230 × 450 turned 30° about (1000, 2000) (engine hand calc, unit 3.6 step 2a)
    const turned = [
      { x_mm: 829.894, y_mm: 1747.756 },
      { x_mm: 1029.08, y_mm: 1862.756 },
      { x_mm: 1170.106, y_mm: 2252.244 },
      { x_mm: 970.92, y_mm: 2137.244 },
    ];
    const [c] = buildPrisms(view({ columns: [{ id: "C1", storey_ids: ["S1"], outline: turned }] }));
    expect(c?.outline).toEqual(turned);
  });

  it("walls get one prism per segment over their storeys", () => {
    const prisms = buildPrisms(
      view({
        walls: [
          {
            id: "W1",
            storey_ids: ["S1", "S2"],
            outlines: [square(0, 0, 100), square(0, 3000, 100)],
          },
        ],
      }),
    );
    expect(prisms.map((p) => [p.id, p.bottom_mm, p.top_mm])).toEqual([
      ["W1", 0, 6500],
      ["W1", 0, 6500],
    ]);
  });

  it("foundations take the engine's levels; ghosted when the depth is a display default", () => {
    const prisms = buildPrisms(
      view({
        foundations: [
          {
            id: "F1",
            supports: ["C1"],
            outlines: [square(0, 0, 615)],
            bottom_mm: -1500,
            top_mm: -1000,
            depth_assumed: false,
          },
          {
            id: "F2",
            supports: ["C9"],
            outlines: [square(9000, 0, 615)],
            bottom_mm: -1000,
            top_mm: -500,
            depth_assumed: true,
          },
        ],
      }),
    );
    expect(only(prisms, "F1")[0]).toMatchObject({ bottom_mm: -1500, top_mm: -1000, ghost: false });
    expect(only(prisms, "F2")[0]).toMatchObject({ bottom_mm: -1000, top_mm: -500, ghost: true });
  });

  it("lowest columns and walls run down to their foundation's top; others keep the storey's", () => {
    const prisms = buildPrisms(
      view({
        columns: [
          { id: "C1", storey_ids: ["S1", "S2"], outline: square(0, 0, 115) },
          { id: "C2", storey_ids: ["S1"], outline: square(6000, 0, 115) }, // no foundation
          { id: "C3", storey_ids: ["S2"], outline: square(0, 4500, 115) }, // not at the lowest
        ],
        walls: [{ id: "W1", storey_ids: ["S1"], outlines: [square(3000, 9000, 100)] }],
        foundations: [
          {
            id: "F1",
            supports: ["C1"],
            outlines: [square(0, 0, 615)],
            bottom_mm: -1500,
            top_mm: -1000,
            depth_assumed: false,
          },
          {
            id: "F2",
            supports: ["W1"],
            outlines: [square(3000, 9000, 300)],
            bottom_mm: -1200,
            top_mm: -900,
            depth_assumed: false,
          },
          {
            id: "F3",
            supports: ["C3"],
            outlines: [square(0, 4500, 615)],
            bottom_mm: -1500,
            top_mm: -1000,
            depth_assumed: false,
          },
        ],
      }),
    );
    expect(only(prisms, "C1")[0]).toMatchObject({ bottom_mm: -1000, top_mm: 6500 });
    expect(only(prisms, "C2")[0]).toMatchObject({ bottom_mm: 0 });
    expect(only(prisms, "C3")[0]).toMatchObject({ bottom_mm: 3500 });
    expect(only(prisms, "W1")[0]).toMatchObject({ bottom_mm: -900, top_mm: 3500 });
  });

  it("the scene box spans every prism", () => {
    const prisms = buildPrisms(
      view({
        columns: [{ id: "C1", storey_ids: ["S1", "S2"], outline: square(0, 0, 115) }],
        foundations: [
          {
            id: "F1",
            supports: ["C1"],
            outlines: [square(0, 0, 615)],
            bottom_mm: -1500,
            top_mm: -1000,
            depth_assumed: false,
          },
        ],
      }),
    );
    expect(sceneBox(prisms)).toEqual({ min: [-615, -615, -1500], max: [615, 615, 6500] });
    expect(sceneBox([])).toBeNull();
  });
});

const grey = () => [0.5, 0.5, 0.5] as const;
const ND = { status: "not_designed", storey_ids: [] } as const;

describe("buildMeshes", () => {
  it("a box: 12 triangles (top, bottom, 4 sides), its element's ranges and colours", () => {
    const prism: Prism = {
      id: "C1",
      kind: "column",
      outline: square(0, 0, 100),
      bottom_mm: 0,
      top_mm: 3000,
      ghost: false,
      ...ND,
    };
    const [mesh] = buildMeshes([prism], grey);
    if (!mesh) throw new Error("no mesh");
    const position = mesh.geometry.getAttribute("position");
    expect(position.count).toBe(36);
    expect(mesh.triangleElement).toEqual(Array(12).fill("C1"));
    expect(mesh.ranges.get("C1")).toEqual([[0, 36]]);
    expect(mesh.geometry.getAttribute("color").getX(35)).toBeCloseTo(0.5);
    // the first two triangles are the top, facing up
    const normal = mesh.geometry.getAttribute("normal");
    expect(normal.getZ(0)).toBeCloseTo(1);
    expect(position.getZ(0)).toBe(3000);
  });

  it("a clockwise outline still gives an upward top face", () => {
    const cw = square(0, 0, 100).reverse();
    const [mesh] = buildMeshes(
      [{ id: "C1", kind: "column", outline: cw, bottom_mm: 0, top_mm: 1, ghost: false, ...ND }],
      grey,
    );
    expect(mesh?.geometry.getAttribute("normal").getZ(0)).toBeCloseTo(1);
  });

  it("one mesh per kind, ghosted foundations apart; an element's prisms share its ranges", () => {
    const meshes = buildMeshes(
      [
        {
          id: "C1",
          kind: "column",
          outline: square(0, 0, 100),
          bottom_mm: 0,
          top_mm: 1,
          ghost: false,
          ...ND,
        },
        {
          id: "C2",
          kind: "column",
          outline: square(9, 0, 100),
          bottom_mm: 0,
          top_mm: 1,
          ghost: false,
          ...ND,
        },
        {
          id: "W1",
          kind: "wall",
          outline: square(0, 0, 50),
          bottom_mm: 0,
          top_mm: 1,
          ghost: false,
          ...ND,
        },
        {
          id: "W1",
          kind: "wall",
          outline: square(0, 9, 50),
          bottom_mm: 0,
          top_mm: 1,
          ghost: false,
          ...ND,
        },
        {
          id: "F1",
          kind: "foundation",
          outline: square(0, 0, 600),
          bottom_mm: -1,
          top_mm: 0,
          ghost: true,
          ...ND,
        },
      ],
      grey,
    );
    expect(meshes.map((m) => [m.key, m.ghost])).toEqual([
      ["column", false],
      ["wall", false],
      ["foundation-ghost", true],
    ]);
    expect(meshes[1]?.ranges.get("W1")).toEqual([
      [0, 36],
      [36, 36],
    ]);
  });
});

describe("cameraPose", () => {
  const box = { min: [0, 0, 0], max: [36000, 30000, 45000] } as const;
  const b = { min: [...box.min], max: [...box.max] } as {
    min: [number, number, number];
    max: [number, number, number];
  };

  it("Top looks down with plan y up; Front from −y; Side from +x", () => {
    const top = cameraPose(b, "top", 40, 1.6);
    expect(top.target).toEqual([18000, 15000, 22500]);
    expect(top.position[0]).toBe(18000);
    expect(top.position[2]).toBeGreaterThan(45000);
    expect(top.up).toEqual([0, 1, 0]);
    expect(cameraPose(b, "front", 40, 1.6).position[1]).toBeLessThan(0);
    expect(cameraPose(b, "side", 40, 1.6).position[0]).toBeGreaterThan(36000);
  });

  it("the distance fits the box's sphere in the narrower view angle; fit keeps a direction", () => {
    const radius = Math.hypot(36000, 30000, 45000) / 2;
    const pose = cameraPose(b, "fit", 40, 1.6, [0, -1, 0]);
    const distance = Math.hypot(...pose.position.map((v, i) => v - (pose.target[i] ?? 0)));
    expect(distance).toBeCloseTo(radius / Math.sin((20 * Math.PI) / 180), 3);
    expect(pose.position[0]).toBeCloseTo(18000);
    // a tall narrow view (aspect 0.5) needs to stand further back
    const narrow = cameraPose(b, "iso", 40, 0.5);
    expect(
      Math.hypot(...narrow.position.map((v, i) => v - (narrow.target[i] ?? 0))),
    ).toBeGreaterThan(distance);
  });
});

/** A 15-storey 6 × 6 bay model shaped like the engine's view (2584 elements' worth). */
function fifteenStoreys(): ModelView {
  const xs = [0, 1, 2, 3, 4, 5, 6].map((i) => i * 6000);
  const ys = [0, 1, 2, 3, 4, 5, 6].map((j) => j * 5000);
  const storeys = Array.from({ length: 15 }, (_, k) => ({
    id: `S${String(k + 1)}`,
    bottom_mm: k * 3000,
    top_mm: (k + 1) * 3000,
  }));
  const columns = [];
  const beams = [];
  const slabs = [];
  for (const s of storeys) {
    for (const x of xs)
      for (const y of ys)
        columns.push({
          id: `C${s.id}-${String(x)}-${String(y)}`,
          storey_ids: [s.id],
          outline: square(x, y, 115),
        });
    for (const y of ys)
      for (let i = 0; i < 6; i++)
        beams.push({
          id: `B${s.id}-x${String(i)}-${String(y)}`,
          storey_id: s.id,
          h_mm: 450,
          outline: square((xs[i] ?? 0) + 3000, y, 115),
        });
    for (const x of xs)
      for (let j = 0; j < 6; j++)
        beams.push({
          id: `B${s.id}-y${String(j)}-${String(x)}`,
          storey_id: s.id,
          h_mm: 450,
          outline: square(x, (ys[j] ?? 0) + 2500, 115),
        });
    for (let i = 0; i < 6; i++)
      for (let j = 0; j < 6; j++)
        slabs.push({
          id: `S${s.id}-${String(i)}-${String(j)}`,
          storey_id: s.id,
          thickness_mm: 150,
          polygon: square((xs[i] ?? 0) + 3000, (ys[j] ?? 0) + 2500, 2400),
        });
  }
  const foundations = xs.flatMap((x) =>
    ys.map((y) => ({
      id: `F${String(x)}-${String(y)}`,
      supports: [],
      outlines: [square(x, y, 615)],
      bottom_mm: -1500,
      top_mm: -1000,
      depth_assumed: false,
    })),
  );
  return view({ storeys, columns, beams, slabs, foundations });
}

describe("rebuild time (founder: measure after an edit on the 15-storey model)", () => {
  it("prisms and merged meshes for 2584 elements build well inside a frame budget of edits", () => {
    const model = fifteenStoreys();
    buildMeshes(buildPrisms(model), grey); // warm up
    const times: number[] = [];
    for (let run = 0; run < 3; run++) {
      const start = performance.now();
      const meshes = buildMeshes(buildPrisms(model), grey);
      times.push(performance.now() - start);
      expect(meshes.reduce((n, m) => n + m.ranges.size, 0)).toBe(735 + 1260 + 540 + 49);
    }
    console.info(
      `3D rebuild, 15 storeys / 2584 elements: ${times.map((t) => t.toFixed(0)).join(", ")} ms`,
    );
    expect(Math.min(...times)).toBeLessThan(1000);
  });
});

describe("repaint time (step 2: colour changes never rebuild)", () => {
  it("repainting every element, then one hover change, on the 15-storey model", () => {
    const meshes = buildMeshes(buildPrisms(fifteenStoreys()), grey);
    const owner = owners(meshes);
    const ids = [...owner.keys()];
    const all: number[] = [];
    for (let run = 0; run < 3; run++) {
      const start = performance.now();
      for (const id of ids) {
        const mesh = owner.get(id);
        if (mesh) paint(mesh, id, [0.2, 0.6, 0.4]);
      }
      all.push(performance.now() - start);
    }
    const start = performance.now();
    for (const id of ids.slice(0, 2)) {
      const mesh = owner.get(id);
      if (mesh) paint(mesh, id, [1, 1, 1]);
    }
    const one = performance.now() - start;
    console.info(
      `3D repaint, 15 storeys: all ${all.map((t) => t.toFixed(1)).join(", ")} ms; hover ${one.toFixed(2)} ms`,
    );
    expect(Math.min(...all)).toBeLessThan(100);
    expect(one).toBeLessThan(5);
  });
});
