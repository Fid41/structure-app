// A generated 15-storey building for the 3D view's performance checks (spec 13 step 3): 6 × 6
// bays of 6 × 5 m, 3 m storeys, a column at every grid point, beams on every grid line, a
// slab in every bay and a pad under every column: 2 584 elements shaped like the engine's
// model view, with only the fields the 3D scene reads. A test load, not model data; used by
// the geometry tests and the dev page `#/dev/view3d-perf`.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";

export interface PlanPoint {
  x_mm: number;
  y_mm: number;
}

export const square = (x: number, y: number, half: number): PlanPoint[] => [
  { x_mm: x - half, y_mm: y - half },
  { x_mm: x + half, y_mm: y - half },
  { x_mm: x + half, y_mm: y + half },
  { x_mm: x - half, y_mm: y + half },
];

/** An engine-shaped view with only the fields the 3D scene reads. */
export function sceneView(parts: Partial<Record<string, unknown[]>>): ModelView {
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

export const FIFTEEN_STOREY_ELEMENTS = 735 + 1260 + 540 + 49;

export function fifteenStoreys(): ModelView {
  const status = "not_designed";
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
          status,
        });
    for (const y of ys)
      for (let i = 0; i < 6; i++)
        beams.push({
          id: `B${s.id}-x${String(i)}-${String(y)}`,
          storey_id: s.id,
          h_mm: 450,
          outline: square((xs[i] ?? 0) + 3000, y, 115),
          status,
        });
    for (const x of xs)
      for (let j = 0; j < 6; j++)
        beams.push({
          id: `B${s.id}-y${String(j)}-${String(x)}`,
          storey_id: s.id,
          h_mm: 450,
          outline: square(x, (ys[j] ?? 0) + 2500, 115),
          status,
        });
    for (let i = 0; i < 6; i++)
      for (let j = 0; j < 6; j++)
        slabs.push({
          id: `S${s.id}-${String(i)}-${String(j)}`,
          storey_id: s.id,
          thickness_mm: 150,
          polygon: square((xs[i] ?? 0) + 3000, (ys[j] ?? 0) + 2500, 2400),
          status,
        });
  }
  const foundations = xs.flatMap((x) =>
    ys.map((y) => ({
      id: `F${String(x)}-${String(y)}`,
      supports: [],
      outlines: [square(x, y, 615)],
      bottom_mm: -1500,
      top_mm: -1000,
      outline_tops_mm: [-1000],
      depth_assumed: false,
      status,
    })),
  );
  return sceneView({ storeys, columns, beams, slabs, foundations });
}
