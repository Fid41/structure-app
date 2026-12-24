// Edge lines of the 3D scene (spec 13 step 3, founder): every prism's top ring, bottom ring
// and one vertical edge per outline corner, merged into one line geometry per mesh key (per
// element type, ghosted foundations apart), so edges add a few draw calls and no object per
// element. The colour is the material's (a theme token); each vertex carries an RGBA colour
// whose alpha says how strong the edge is: the current storey's edges are drawn stronger by
// rewriting the alpha of that storey's vertex ranges, never by rebuilding. Display only.
import { BufferAttribute, BufferGeometry } from "three";
import type { Prism, PrismKind } from "./sceneGeometry";

/** Edge strength (alpha): ordinary, on the plan's current storey, ghosted foundations. */
export const EDGE_ALPHA = 0.35;
export const EDGE_ALPHA_CURRENT = 1;
export const EDGE_ALPHA_GHOST = 0.15;

export interface MergedEdges {
  key: string; // same key as the faces' mesh
  kind: PrismKind;
  ghost: boolean;
  /** Edges of not-designed elements, drawn dashed in the status colouring (spec 28): their
   * grey is the footings' type grey, so the dash tells them apart. */
  undesigned: boolean;
  geometry: BufferGeometry;
  /** Vertex ranges (first vertex, count) of the prisms on each storey. */
  storeyRanges: Map<string, [number, number][]>;
}

export function buildEdges(prisms: readonly Prism[]): MergedEdges[] {
  const groups = new Map<string, Prism[]>();
  for (const p of prisms) {
    const designed = p.status === "not_designed" ? "" : "-designed";
    const key = `${p.kind}${p.ghost ? "-ghost" : ""}${designed}`;
    const list = groups.get(key);
    if (list) list.push(p);
    else groups.set(key, [p]);
  }
  return [...groups].map(([key, list]) => mergeEdges(key, list));
}

function mergeEdges(key: string, prisms: readonly Prism[]): MergedEdges {
  const ghost = key.includes("-ghost");
  let vertices = 0;
  for (const p of prisms) vertices += p.outline.length * 6; // 3 segments per corner
  const positions = new Float32Array(vertices * 3);
  const colours = new Float32Array(vertices * 4).fill(1);
  const storeyRanges = new Map<string, [number, number][]>();
  let v = 0;
  const put = (x: number, y: number, z: number) => {
    positions[v * 3] = x;
    positions[v * 3 + 1] = y;
    positions[v * 3 + 2] = z;
    colours[v * 4 + 3] = ghost ? EDGE_ALPHA_GHOST : EDGE_ALPHA;
    v++;
  };
  for (const p of prisms) {
    const start = v;
    const ring = p.outline;
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i];
      const b = ring[(i + 1) % ring.length];
      if (!a || !b) continue;
      put(a.x_mm, a.y_mm, p.top_mm);
      put(b.x_mm, b.y_mm, p.top_mm);
      put(a.x_mm, a.y_mm, p.bottom_mm);
      put(b.x_mm, b.y_mm, p.bottom_mm);
      put(a.x_mm, a.y_mm, p.bottom_mm);
      put(a.x_mm, a.y_mm, p.top_mm);
    }
    for (const id of p.storey_ids) {
      const list = storeyRanges.get(id);
      if (list) list.push([start, v - start]);
      else storeyRanges.set(id, [[start, v - start]]);
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.setAttribute("color", new BufferAttribute(colours, 4));
  geometry.computeBoundingSphere();
  const first = prisms[0];
  const undesigned = !key.endsWith("-designed");
  return { key, kind: first ? first.kind : "column", ghost, undesigned, geometry, storeyRanges };
}

/** Sets the edges of `storeyId` to `alpha` (ghosted edges are never strengthened). */
export function setStoreyAlpha(edges: MergedEdges, storeyId: string, alpha: number): void {
  const ranges = edges.storeyRanges.get(storeyId);
  if (!ranges || edges.ghost) return;
  const attribute = edges.geometry.getAttribute("color");
  const array = attribute.array as Float32Array;
  for (const [start, count] of ranges)
    for (let i = start; i < start + count; i++) array[i * 4 + 3] = alpha;
  attribute.needsUpdate = true;
}

/** Strengthens the current storey's edges, putting the previous one back first. */
export function markCurrentStorey(
  edges: readonly MergedEdges[],
  previous: string | null,
  current: string | null,
): void {
  for (const e of edges) {
    if (previous !== null) setStoreyAlpha(e, previous, EDGE_ALPHA);
    if (current !== null) setStoreyAlpha(e, current, EDGE_ALPHA_CURRENT);
  }
}
