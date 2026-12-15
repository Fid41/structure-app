// The 3D scene's solids from the engine's model view (spec 13 step 1), display only: each
// element is a prism, the engine's plan outline (world mm) between a bottom and a top level
// (world mm, from the engine's storey and foundation levels). Columns run from the bottom of
// their lowest storey to the top of their highest; beams and slabs hang from their storey's
// top (beam tops flush with the slab top); walls cover their storeys, one prism per segment;
// foundations sit at the engine's display levels, ghosted when the founding depth is a
// display default. A column or wall at the lowest storey with a foundation under it runs
// down to the foundation's top (founder). Never used for engineering.
//
// Step 2: each prism carries its element's status and storeys. A storey filter (from…to)
// keeps the elements on those storeys, with columns and walls cut to the range (founder);
// foundations show only while the lowest storey does. `storeyAt` gives the storey a click
// hit (founder: the storey containing the hit point's height).
import type { ElementStatus } from "../../components/status";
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
  status: ElementStatus;
  /** The storeys the element is on, lowest first (none for a foundation). */
  storey_ids: readonly string[];
}

/** Storeys shown, lowest and highest (ids); null = every storey. */
export interface StoreyFilter {
  from: string;
  to: string;
}

export interface SceneBox {
  min: [number, number, number];
  max: [number, number, number];
}

export function buildPrisms(view: ModelView, filter: StoreyFilter | null = null): Prism[] {
  const storeys = view.storeys;
  const index = new Map(storeys.map((st, i) => [st.id, i]));
  const range = shownRange(view, filter);
  // The top of the foundation under each support (column or wall).
  const footing = new Map<string, number>();
  for (const f of view.foundations) for (const s of f.supports) footing.set(s, f.top_mm);
  /** The element's storeys cut to the shown range, and its levels; null when none shows. */
  const span = (ids: readonly string[], id: string) => {
    const own = ids.map((sid) => index.get(sid) ?? -1).filter((i) => i >= 0);
    if (own.length === 0) return null;
    const first = Math.max(Math.min(...own), range[0]);
    const last = Math.min(Math.max(...own), range[1]);
    const bottom = storeys[first];
    const top = storeys[last];
    if (first > last || !bottom || !top) return null;
    const below = first === 0 ? footing.get(id) : undefined;
    return {
      bottom_mm: below ?? bottom.bottom_mm,
      top_mm: top.top_mm,
      storey_ids: storeys.slice(first, last + 1).map((st) => st.id),
    };
  };
  const shown = (storeyId: string) => {
    const i = index.get(storeyId);
    return i !== undefined && i >= range[0] && i <= range[1] ? storeys[i] : undefined;
  };
  const prisms: Prism[] = [];
  for (const c of view.columns) {
    const z = span(c.storey_ids, c.id);
    if (z)
      prisms.push({
        id: c.id,
        kind: "column",
        outline: c.outline,
        ...z,
        ghost: false,
        status: c.status,
      });
  }
  for (const w of view.walls) {
    const z = span(w.storey_ids, w.id);
    if (z)
      for (const band of w.outlines)
        prisms.push({
          id: w.id,
          kind: "wall",
          outline: band,
          ...z,
          ghost: false,
          status: w.status,
        });
  }
  for (const b of view.beams) {
    const storey = shown(b.storey_id);
    if (!storey) continue;
    prisms.push({
      id: b.id,
      kind: "beam",
      outline: b.outline,
      bottom_mm: storey.top_mm - b.h_mm,
      top_mm: storey.top_mm,
      ghost: false,
      status: b.status,
      storey_ids: [storey.id],
    });
  }
  for (const s of view.slabs) {
    const storey = shown(s.storey_id);
    if (!storey || s.polygon === null) continue; // a broken slab has no outline
    prisms.push({
      id: s.id,
      kind: "slab",
      outline: s.polygon,
      bottom_mm: storey.top_mm - s.thickness_mm,
      top_mm: storey.top_mm,
      ghost: false,
      status: s.status,
      storey_ids: [storey.id],
    });
  }
  if (range[0] === 0)
    for (const f of view.foundations) {
      f.outlines.forEach((outline, k) => {
        prisms.push({
          id: f.id,
          kind: "foundation",
          outline,
          bottom_mm: f.bottom_mm,
          top_mm: f.outline_tops_mm[k] ?? f.top_mm, // a strap beam at its own depth
          ghost: f.depth_assumed,
          status: f.status,
          storey_ids: [],
        });
      });
    }
  return prisms;
}

/** The shown storeys as indices (lowest, highest); every storey without a filter. */
function shownRange(view: ModelView, filter: StoreyFilter | null): [number, number] {
  const all: [number, number] = [0, view.storeys.length - 1];
  if (filter === null) return all;
  const a = view.storeys.findIndex((st) => st.id === filter.from);
  const b = view.storeys.findIndex((st) => st.id === filter.to);
  if (a < 0 || b < 0) return all; // a storey that no longer exists: show everything
  return [Math.min(a, b), Math.max(a, b)];
}

/** The storey a click at height `z_mm` on this prism is on (founder): among the element's
 * storeys, the one containing z (a level between two storeys belongs to the upper one, the
 * top storey keeps its top); below its first storey (a column run down to its foundation)
 * the first. A foundation (no storeys) → the lowest storey. */
export function storeyAt(view: ModelView, prism: Prism, z_mm: number): string | null {
  if (prism.storey_ids.length === 0) return view.storeys[0]?.id ?? null;
  const own = view.storeys.filter((st) => prism.storey_ids.includes(st.id));
  const hit = own.find((st) => z_mm >= st.bottom_mm && z_mm < st.top_mm);
  if (hit) return hit.id;
  const first = own[0];
  const last = own[own.length - 1];
  if (!first || !last) return null;
  return z_mm < first.bottom_mm ? first.id : last.id;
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

/** The structural grid lines (engine ends, visible grids) as segment end points, at the
 * floor level of the plan's current storey (spec 13 step 3, founder), else the lowest. */
export function gridLinePoints(view: ModelView, currentStoreyId: string | null): number[] {
  const storey = view.storeys.find((st) => st.id === currentStoreyId) ?? view.storeys[0];
  const z = storey?.bottom_mm ?? 0;
  const points: number[] = [];
  for (const g of view.grids)
    if (g.visible)
      for (const l of g.lines)
        points.push(l.start.x_mm, l.start.y_mm, z, l.end.x_mm, l.end.y_mm, z);
  return points;
}
