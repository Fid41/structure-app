// The 3D scene's solids from the engine's model view (spec 13 step 1), display only: each
// element is a prism, the engine's plan outline (world mm) between a bottom and a top level
// (world mm, from the engine's storey and foundation levels). Columns run from the bottom of
// their lowest storey to the top of their highest; beams and slabs hang from their storey's
// top (beam tops flush with the slab top); walls cover their storeys, one prism per segment;
// foundations sit at the engine's display levels, ghosted when the founding depth is a
// display default. A column or wall at the lowest storey with a foundation under it runs
// down to the foundation's top (founder). Never used for engineering.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import type { WorldPoint } from "../canvas/transform";

export type PrismKind = "column" | "beam" | "slab" | "wall" | "foundation";

export interface Prism {
  id: string;
  kind: PrismKind;
  outline: readonly WorldPoint[];
  bottom_mm: number;
  top_mm: number;
  /** Drawn translucent (a foundation whose founding depth is a display default). */
  ghost: boolean;
}

export interface SceneBox {
  min: [number, number, number];
  max: [number, number, number];
}

export function buildPrisms(view: ModelView): Prism[] {
  const storeys = new Map(view.storeys.map((s) => [s.id, s]));
  const lowest = view.storeys[0]?.id;
  // The top of the foundation under each support (column or wall).
  const footing = new Map<string, number>();
  for (const f of view.foundations) for (const s of f.supports) footing.set(s, f.top_mm);
  const span = (ids: readonly string[], id: string) => {
    const first = storeys.get(ids[0] ?? "");
    const last = storeys.get(ids[ids.length - 1] ?? "");
    if (!first || !last) return null;
    const below = ids[0] === lowest ? footing.get(id) : undefined;
    return { bottom_mm: below ?? first.bottom_mm, top_mm: last.top_mm };
  };
  const prisms: Prism[] = [];
  for (const c of view.columns) {
    const z = span(c.storey_ids, c.id);
    if (z) prisms.push({ id: c.id, kind: "column", outline: c.outline, ...z, ghost: false });
  }
  for (const w of view.walls) {
    const z = span(w.storey_ids, w.id);
    if (z)
      for (const band of w.outlines)
        prisms.push({ id: w.id, kind: "wall", outline: band, ...z, ghost: false });
  }
  for (const b of view.beams) {
    const top = storeys.get(b.storey_id)?.top_mm;
    if (top === undefined) continue;
    prisms.push({
      id: b.id,
      kind: "beam",
      outline: b.outline,
      bottom_mm: top - b.h_mm,
      top_mm: top,
      ghost: false,
    });
  }
  for (const s of view.slabs) {
    const top = storeys.get(s.storey_id)?.top_mm;
    if (top === undefined || s.polygon === null) continue; // a broken slab has no outline
    prisms.push({
      id: s.id,
      kind: "slab",
      outline: s.polygon,
      bottom_mm: top - s.thickness_mm,
      top_mm: top,
      ghost: false,
    });
  }
  for (const f of view.foundations) {
    for (const outline of f.outlines) {
      prisms.push({
        id: f.id,
        kind: "foundation",
        outline,
        bottom_mm: f.bottom_mm,
        top_mm: f.top_mm,
        ghost: f.depth_assumed,
      });
    }
  }
  return prisms;
}

/** The box around every prism (zoom to fit); null for an empty scene. */
export function sceneBox(prisms: readonly Prism[]): SceneBox | null {
  if (prisms.length === 0) return null;
  const min: [number, number, number] = [Infinity, Infinity, Infinity];
  const max: [number, number, number] = [-Infinity, -Infinity, -Infinity];
  for (const p of prisms) {
    for (const q of p.outline) {
      min[0] = Math.min(min[0], q.x_mm);
      min[1] = Math.min(min[1], q.y_mm);
      max[0] = Math.max(max[0], q.x_mm);
      max[1] = Math.max(max[1], q.y_mm);
    }
    min[2] = Math.min(min[2], p.bottom_mm);
    max[2] = Math.max(max[2], p.top_mm);
  }
  return { min, max };
}
