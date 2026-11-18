// Snapping service (spec 09 step 4). Priority: grid intersections > element endpoints >
// element midpoints > grid lines; a higher kind within the tolerance wins over a nearer
// lower kind; within a kind the nearest wins. The tolerance is in screen pixels, so it
// covers more plan distance when zoomed out. Intersection points and line ends come from
// the engine; this only measures distances to the cursor and finds the closest point on a
// drawn line (interaction geometry, never engineering). Each result carries its source so
// spec 10 can place nodes that follow the grid.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import {
  screenToWorld,
  worldToScreen,
  type ScreenPoint,
  type ViewTransform,
  type WorldPoint,
} from "./transform";

/** Snap tolerance in screen pixels (interaction value). */
export const SNAP_TOLERANCE_px = 10;

export type SnapKind = "intersection" | "endpoint" | "midpoint" | "line";
const PRIORITY: readonly SnapKind[] = ["intersection", "endpoint", "midpoint", "line"];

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

export interface SnapTargets {
  intersections: { point: WorldPoint; label: string; sources: LineRef[] }[];
  lines: { start: WorldPoint; end: WorldPoint; ref: LineRef }[];
  segments: ElementSegment[];
}

/** Snap targets from the engine view (visible grids only) and the element segments. */
export function snapTargets(
  view: ModelView | null,
  segments: readonly ElementSegment[] = [],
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
  };
}

interface Candidate extends Omit<SnapResult, "screen"> {
  distance_px: number;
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
  for (const l of targets.lines) {
    const point = closestOnSegment(cursor, l.start, l.end);
    add("line", point, `On line ${l.ref.line_label} (${l.ref.grid_id})`, { lines: [l.ref] });
  }
  return out;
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
  for (const kind of PRIORITY) {
    const best = near
      .filter((c) => c.kind === kind)
      .reduce<Candidate | null>(
        (a, c) => (a === null || c.distance_px < a.distance_px ? c : a),
        null,
      );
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
