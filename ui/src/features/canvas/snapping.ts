// Snapping service (spec 09 step 4; spec 11 step 3b). Priority: grid intersections > element
// endpoints > element midpoints > underlay vertices and centres > grid lines; a higher rank
// within the tolerance wins over a nearer lower one; within a rank the nearest wins, except
// that an underlay centre wins over underlay vertices while the cursor is inside its shape. The tolerance is in screen pixels, so it
// covers more plan distance when zoomed out. Intersection points and line ends come from
// the engine; this only measures distances to the cursor and finds the closest point on a
// drawn line (interaction geometry, never engineering). Each result carries its source so
// spec 10 can place nodes that follow the grid.
import type { components } from "../../api/generated/schema";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { nearestVertex, type PreparedGeometry } from "../underlay/geometry";
import {
  screenToWorld,
  worldToScreen,
  type ScreenPoint,
  type ViewTransform,
  type WorldPoint,
} from "./transform";

/** Snap tolerance in screen pixels (interaction value). */
export const SNAP_TOLERANCE_px = 10;

export type SnapKind =
  "intersection" | "endpoint" | "midpoint" | "underlay_vertex" | "underlay_centre" | "line";
/** Rank of each kind (lower wins); underlay vertices and centres share a rank (founder). */
const RANK: Record<SnapKind, number> = {
  intersection: 0,
  endpoint: 1,
  midpoint: 2,
  underlay_vertex: 3,
  underlay_centre: 3,
  line: 4,
};
const RANKS = [...new Set(Object.values(RANK))].sort((x, y) => x - y);

export interface LineRef {
  grid_id: string;
  line_label: string;
}

export interface SnapSource {
  /** Grid lines through the point (intersection: every line; line: the one line). */
  lines: LineRef[];
  /** The element whose end or middle it is. */
  element_id?: string;
  /** The node at an element end (placements then reuse it). */
  node_id?: string;
}

export interface SnapResult {
  kind: SnapKind;
  point: WorldPoint;
  screen: ScreenPoint;
  /** Shown beside the marker and in the status bar. */
  label: string;
  source: SnapSource;
}

/** An element drawn as a segment (beams, walls; spec 10), with its end nodes if known. */
export interface ElementSegment {
  id: string;
  start: WorldPoint;
  end: WorldPoint;
  start_node?: string;
  end_node?: string;
}

/** The shown underlay's points: its prepared geometry (stored units), the engine's transform
 * to world mm and the layers shown. */
export interface UnderlaySnap {
  prepared: PreparedGeometry;
  transform: components["schemas"]["TransformOut"];
  visible: ReadonlySet<number>;
}

export interface SnapTargets {
  intersections: { point: WorldPoint; label: string; sources: LineRef[] }[];
  lines: { start: WorldPoint; end: WorldPoint; ref: LineRef }[];
  segments: ElementSegment[];
  underlay: UnderlaySnap | null;
}

/** Snap targets from the engine view (visible grids only) and the element segments. */
export function snapTargets(
  view: ModelView | null,
  segments: readonly ElementSegment[] = [],
  underlay: UnderlaySnap | null = null,
): SnapTargets {
  const grids = view?.grids.filter((g) => g.visible) ?? [];
  return {
    intersections: view?.intersections ?? [],
    lines: grids.flatMap((g) =>
      g.lines.map((l) => ({
        start: l.start,
        end: l.end,
        ref: { grid_id: g.id, line_label: l.label },
      })),
    ),
    segments: [...segments],
    underlay,
  };
}

interface Candidate extends Omit<SnapResult, "screen"> {
  distance_px: number;
  /** An underlay centre whose shape holds the cursor (wins over vertices of its rank). */
  inside?: boolean;
}

function distancePx(t: ViewTransform, a: WorldPoint, b: WorldPoint): number {
  return Math.hypot(a.x_mm - b.x_mm, a.y_mm - b.y_mm) * t.scale;
}

/** The point of segment a-b nearest to p, kept within the segment. */
export function closestOnSegment(p: WorldPoint, a: WorldPoint, b: WorldPoint): WorldPoint {
  const dx = b.x_mm - a.x_mm;
  const dy = b.y_mm - a.y_mm;
  const length2 = dx * dx + dy * dy;
  if (length2 === 0) return a;
  const along = ((p.x_mm - a.x_mm) * dx + (p.y_mm - a.y_mm) * dy) / length2;
  const t = Math.min(1, Math.max(0, along));
  return { x_mm: a.x_mm + t * dx, y_mm: a.y_mm + t * dy };
}

function candidates(cursor: WorldPoint, t: ViewTransform, targets: SnapTargets): Candidate[] {
  const out: Candidate[] = [];
  const add = (kind: SnapKind, point: WorldPoint, label: string, source: SnapSource) =>
    out.push({ kind, point, label, source, distance_px: distancePx(t, cursor, point) });
  for (const i of targets.intersections) {
    add("intersection", i.point, `Intersection ${i.label}`, { lines: i.sources });
  }
  for (const s of targets.segments) {
    const end = (node: string | undefined): SnapSource =>
      node === undefined
        ? { lines: [], element_id: s.id }
        : { lines: [], element_id: s.id, node_id: node };
    add("endpoint", s.start, `Endpoint ${s.id}`, end(s.start_node));
    add("endpoint", s.end, `Endpoint ${s.id}`, end(s.end_node));
    const middle = { x_mm: (s.start.x_mm + s.end.x_mm) / 2, y_mm: (s.start.y_mm + s.end.y_mm) / 2 };
    add("midpoint", middle, `Midpoint ${s.id}`, { lines: [], element_id: s.id });
  }
  if (targets.underlay !== null) out.push(...underlayCandidates(cursor, t, targets.underlay));
  for (const l of targets.lines) {
    const point = closestOnSegment(cursor, l.start, l.end);
    add("line", point, `On line ${l.ref.line_label} (${l.ref.grid_id})`, { lines: [l.ref] });
  }
  return out;
}

/** Underlay vertex and centres near the cursor, on the shown layers. The cursor goes into
 * the drawing's stored units through the inverse of the engine's transform, and the points
 * found come back to world mm through it. */
function underlayCandidates(cursor: WorldPoint, t: ViewTransform, u: UnderlaySnap): Candidate[] {
  const { a, b, c, d, e, f } = u.transform;
  const det = a * d - b * c;
  if (det === 0) return [];
  const toWorld = (x: number, y: number): WorldPoint => ({
    x_mm: a * x + c * y + e,
    y_mm: b * x + d * y + f,
  });
  const qx = cursor.x_mm - e;
  const qy = cursor.y_mm - f;
  const at = { x: (d * qx - c * qy) / det, y: (-b * qx + a * qy) / det };
  const radius = SNAP_TOLERANCE_px / (t.scale * Math.hypot(a, b));
  const layerName = (i: number) => u.prepared.layers[i] ?? "";
  const out: Candidate[] = [];
  const vertex = nearestVertex(u.prepared.index, at, radius, u.visible);
  if (vertex !== null) {
    const point = toWorld(vertex.x, vertex.y);
    out.push({
      kind: "underlay_vertex",
      point,
      label: `Underlay vertex (${layerName(vertex.layer)})`,
      source: { lines: [] },
      distance_px: distancePx(t, cursor, point),
    });
  }
  for (const centre of u.prepared.centres) {
    if (!u.visible.has(centre.layer)) continue;
    const dx = centre.x - at.x;
    const dy = centre.y - at.y;
    if (dx * dx + dy * dy > radius * radius) continue;
    const point = toWorld(centre.x, centre.y);
    const { box } = centre;
    out.push({
      kind: "underlay_centre",
      point,
      label: `Underlay centre (${layerName(centre.layer)})`,
      source: { lines: [] },
      distance_px: distancePx(t, cursor, point),
      inside: at.x >= box.minX && at.x <= box.maxX && at.y >= box.minY && at.y <= box.maxY,
    });
  }
  return out;
}

/** Within one rank: a centre whose shape holds the cursor first, then the nearest. */
function better(a: Candidate, b: Candidate): boolean {
  const aInside = a.inside === true;
  const bInside = b.inside === true;
  if (aInside !== bInside) return aInside;
  return a.distance_px < b.distance_px;
}

/** The snap for a cursor at screen point `at`, or null when nothing is within tolerance. */
export function snap(
  at: ScreenPoint,
  t: ViewTransform,
  targets: SnapTargets,
  tolerance_px: number = SNAP_TOLERANCE_px,
): SnapResult | null {
  const cursor = screenToWorld(t, at);
  const near = candidates(cursor, t, targets).filter((c) => c.distance_px <= tolerance_px);
  for (const rank of RANKS) {
    const best = near
      .filter((c) => RANK[c.kind] === rank)
      .reduce<Candidate | null>((a, c) => (a === null || better(c, a) ? c : a), null);
    if (best !== null) {
      return {
        kind: best.kind,
        point: best.point,
        label: best.label,
        source: best.source,
        screen: worldToScreen(t, best.point),
      };
    }
  }
  return null;
}
