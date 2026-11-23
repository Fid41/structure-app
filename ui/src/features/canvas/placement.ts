// Placing and picking on the plan (spec 10 steps 2b, 3b). Pure functions over the engine view:
// which snaps a tool accepts, what a click sends, which elements the current storey shows,
// and which element is under the cursor. Interaction geometry only (point in an outline the
// engine computed); never engineering.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import type { BeamStart, PlacementLocation, Tool } from "../editor/editorStore";
import { closestOnSegment, type ElementSegment, type SnapKind, type SnapResult } from "./snapping";
import type { WorldPoint } from "./transform";

export type ColumnPlan = ModelView["columns"][number];
export type BeamPlan = ModelView["beams"][number];
export type WallPlan = ModelView["walls"][number];
export type SlabPlan = ModelView["slabs"][number];
export type PanelPlan = ModelView["panels"][number];
export type FoundationPlan = ModelView["foundations"][number];
export type ElementStatus = ColumnPlan["status"];
type PointTool = "column" | "beam" | "wall";

/** Snaps a placement tool accepts (founder): columns sit at a grid point, a beam end or an
 * underlay point; beams and wall points take any snap. The slab tool picks a panel instead
 * of a snap. An underlay point is sent as a world point: nothing links to the underlay. */
export const ACCEPTED_SNAPS: Record<PointTool, readonly SnapKind[]> = {
  column: ["intersection", "endpoint", "underlay_vertex", "underlay_centre", "line"],
  beam: ["intersection", "endpoint", "midpoint", "underlay_vertex", "underlay_centre", "line"],
  wall: ["intersection", "endpoint", "midpoint", "underlay_vertex", "underlay_centre", "line"],
};

export const NO_SNAP_HINT: Record<PointTool, string> = {
  column: "Snap to a grid point (intersection, grid line, beam end or underlay point)",
  beam: "Snap to a grid point, a beam or an underlay point",
  wall: "Snap to a grid point, a beam, a wall or an underlay point",
};

export const NO_PANEL_HINT = "No closed panel here: click inside beams or walls that close a loop";
/** Hint near a beam outside every panel (slab tool): Tab places a cantilever slab. */
export const cantileverHint = (beamId: string) => `Tab: cantilever slab off ${beamId}`;

/** Hint over a panel that has a slab: "S2 already here". */
export const panelTakenHint = (slabId: string) => `${slabId} already here`;

export function isPointTool(tool: Tool): tool is PointTool {
  return tool === "column" || tool === "beam" || tool === "wall";
}

/** What a click with `tool` places at `snapped`, or null when the tool does not accept it.
 * A beam end is sent as its node; any other snap as the engine's world point. */
export function placementAt(tool: Tool, snapped: SnapResult | null): PlacementLocation | null {
  if (!isPointTool(tool) || snapped === null) return null;
  if (!ACCEPTED_SNAPS[tool].includes(snapped.kind)) return null;
  if (snapped.kind === "endpoint" && snapped.source.node_id !== undefined) {
    return { node: snapped.source.node_id };
  }
  return { x_mm: snapped.point.x_mm, y_mm: snapped.point.y_mm };
}

export interface StoreyPlans {
  columns: ColumnPlan[];
  beams: BeamPlan[];
  walls: WallPlan[];
  slabs: SlabPlan[];
  panels: PanelPlan[];
  /** On the lowest storey only (the engine gives each foundation that storey). */
  foundations: FoundationPlan[];
}

export const NO_PLANS: StoreyPlans = {
  columns: [],
  beams: [],
  walls: [],
  slabs: [],
  panels: [],
  foundations: [],
};

/** Elements drawn on `storeyId`: columns and walls spanning it, beams, slabs, panels and
 * foundations on it. */
export function storeyPlans(view: ModelView | null, storeyId: string | null): StoreyPlans {
  if (view === null || storeyId === null) return NO_PLANS;
  return {
    columns: view.columns.filter((c) => c.storey_ids.includes(storeyId)),
    beams: view.beams.filter((b) => b.storey_id === storeyId),
    walls: view.walls.filter((w) => w.storey_ids.includes(storeyId)),
    slabs: view.slabs.filter((s) => s.storey_id === storeyId),
    panels: view.panels.filter((p) => p.storey_id === storeyId),
    foundations: view.foundations.filter((f) => f.storey_id === storeyId),
  };
}

/** Wall segments for snapping (ends and middles), with their nodes. */
export function wallSegments(walls: readonly WallPlan[]): ElementSegment[] {
  return walls.flatMap((w) =>
    w.points.slice(1).map((end, i) => ({
      id: w.id,
      start: w.points[i] ?? end,
      end,
      start_node: w.nodes[i],
      end_node: w.nodes[i + 1],
    })),
  );
}

/** Twice the signed area: only to pick the innermost of nested panels under the cursor. */
function doubleArea(polygon: readonly WorldPoint[]): number {
  let total = 0;
  polygon.forEach((p, i) => {
    const q = polygon[(i + 1) % polygon.length] ?? p;
    total += p.x_mm * q.y_mm - q.x_mm * p.y_mm;
  });
  return Math.abs(total);
}

/** The engine panel under `p` (the innermost one), or null. Hover only: the engine picks
 * the panel again from the clicked point. */
export function panelAt(p: WorldPoint, panels: readonly PanelPlan[]): PanelPlan | null {
  const inside = panels.filter((panel) => insideOutline(p, panel.polygon));
  return inside.reduce<PanelPlan | null>(
    (best, panel) =>
      best === null || doubleArea(panel.polygon) < doubleArea(best.polygon) ? panel : best,
    null,
  );
}

/** Beams as snap segments (ends and middles), with their end nodes. */
export function beamSegments(beams: readonly BeamPlan[]): ElementSegment[] {
  return beams.map((b) => ({
    id: b.id,
    start: b.start,
    end: b.end,
    start_node: b.start_node,
    end_node: b.end_node,
  }));
}

/** True when `p` is inside the polygon (even-odd rule). */
export function insideOutline(p: WorldPoint, outline: readonly WorldPoint[]): boolean {
  let inside = false;
  for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) {
    const a = outline[i];
    const b = outline[j];
    if (a === undefined || b === undefined) continue;
    const crosses =
      a.y_mm > p.y_mm !== b.y_mm > p.y_mm &&
      p.x_mm < ((b.x_mm - a.x_mm) * (p.y_mm - a.y_mm)) / (b.y_mm - a.y_mm) + a.x_mm;
    if (crosses) inside = !inside;
  }
  return inside;
}

/** The element under `p`, top to bottom: columns, walls, beams, foundation footprints,
 * then slabs (drawn under everything); the last drawn wins within a kind. */
export function elementAt(p: WorldPoint, plans: StoreyPlans): string | null {
  for (const c of [...plans.columns].reverse()) if (insideOutline(p, c.outline)) return c.id;
  for (const w of [...plans.walls].reverse())
    if (w.outlines.some((outline) => insideOutline(p, outline))) return w.id;
  for (const b of [...plans.beams].reverse()) if (insideOutline(p, b.outline)) return b.id;
  for (const f of [...plans.foundations].reverse())
    if (f.outlines.some((outline) => insideOutline(p, outline))) return f.id;
  for (const s of [...plans.slabs].reverse())
    if (s.polygon !== null && insideOutline(p, s.polygon)) return s.id;
  return null;
}

/** The beam whose centreline is nearest `p` within `tolerance_mm`, or null (interaction
 * only: which beam the Tab box would use). */
export function beamNear(
  p: WorldPoint,
  beams: readonly BeamPlan[],
  tolerance_mm: number,
): BeamPlan | null {
  let best: BeamPlan | null = null;
  let bestDistance = tolerance_mm;
  for (const b of beams) {
    const at = closestOnSegment(p, b.start, b.end);
    const distance = Math.hypot(at.x_mm - p.x_mm, at.y_mm - p.y_mm);
    if (distance <= bestDistance) {
      best = b;
      bestDistance = distance;
    }
  }
  return best;
}

/** Same placement twice (the second click of a double-click). */
export function samePlace(a: PlacementLocation, b: PlacementLocation): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Status shown with the colour, never by colour alone (ui-context §2): none until designed. */
export const STATUS_GLYPH: Record<ElementStatus, string> = {
  not_designed: "",
  pass: "✓",
  fail: "✗",
  out_of_date: "⟳",
  override_fail: "✗",
};

export function elementLabel(plan: { label_text: string; status: ElementStatus }): string {
  const glyph = STATUS_GLYPH[plan.status];
  return glyph === "" ? plan.label_text : `${plan.label_text} ${glyph}`;
}

/** A free (cantilever) end as the engine takes it (spec 10 step 2d). */
export interface FreeEndBody {
  toward_x_mm: number;
  toward_y_mm: number;
  length: number;
  along?: { grid_id: string; label: string };
}

/** The typed length as a number in the project unit, or null if it is not one more than
 * 0 (nothing is sent). The engine converts it to mm. */
export function typedLength(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d*\.?\d+$|^\d+\.$/.test(trimmed)) return null;
  const value = Number(trimmed);
  return Number.isFinite(value) && value > 0 ? value : null;
}

/** The free end for `length`: toward the snap (or the cursor), along the first grid line
 * the start and that snap share (both from engine snap data; no geometry here). Null
 * without a cursor point. */
export function freeEnd(
  start: BeamStart,
  snapped: SnapResult | null,
  cursor: WorldPoint | null,
  length: number,
): FreeEndBody | null {
  const toward = snapped?.point ?? cursor;
  if (toward === null) return null;
  const body: FreeEndBody = { toward_x_mm: toward.x_mm, toward_y_mm: toward.y_mm, length };
  const shared = snapped?.source.lines.find((line) =>
    start.lines.some((s) => s.grid_id === line.grid_id && s.line_label === line.line_label),
  );
  if (shared !== undefined) body.along = { grid_id: shared.grid_id, label: shared.line_label };
  return body;
}
