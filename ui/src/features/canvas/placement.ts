// Placing and picking on the plan (spec 10 step 2b). Pure functions over the engine view:
// which snaps a tool accepts, what a click sends, which elements the current storey shows,
// and which element is under the cursor. Interaction geometry only (point in an outline the
// engine computed); never engineering.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import type { PlacementLocation, Tool } from "../editor/editorStore";
import type { ElementSegment, SnapKind, SnapResult } from "./snapping";
import type { WorldPoint } from "./transform";

export type ColumnPlan = ModelView["columns"][number];
export type BeamPlan = ModelView["beams"][number];
export type ElementStatus = ColumnPlan["status"];

/** Snaps a placement tool accepts (founder): columns sit at a grid point or a beam end;
 * beams take any snap. Free placement arrives with the snap toggle. */
export const ACCEPTED_SNAPS: Record<Exclude<Tool, "select">, readonly SnapKind[]> = {
  column: ["intersection", "endpoint", "line"],
  beam: ["intersection", "endpoint", "midpoint", "line"],
};

export const NO_SNAP_HINT: Record<Exclude<Tool, "select">, string> = {
  column: "Snap to a grid point (intersection, grid line or beam end)",
  beam: "Snap to a grid point or a beam",
};

/** What a click with `tool` places at `snapped`, or null when the tool does not accept it.
 * A beam end is sent as its node; any other snap as the engine's world point. */
export function placementAt(tool: Tool, snapped: SnapResult | null): PlacementLocation | null {
  if (tool === "select" || snapped === null) return null;
  if (!ACCEPTED_SNAPS[tool].includes(snapped.kind)) return null;
  if (snapped.kind === "endpoint" && snapped.source.node_id !== undefined) {
    return { node: snapped.source.node_id };
  }
  return { x_mm: snapped.point.x_mm, y_mm: snapped.point.y_mm };
}

export interface StoreyPlans {
  columns: ColumnPlan[];
  beams: BeamPlan[];
}

const NONE: StoreyPlans = { columns: [], beams: [] };

/** Elements drawn on `storeyId`: columns spanning it, beams on it. */
export function storeyPlans(view: ModelView | null, storeyId: string | null): StoreyPlans {
  if (view === null || storeyId === null) return NONE;
  return {
    columns: view.columns.filter((c) => c.storey_ids.includes(storeyId)),
    beams: view.beams.filter((b) => b.storey_id === storeyId),
  };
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

/** The element under `p`: columns (drawn on top) before beams; the last drawn wins. */
export function elementAt(p: WorldPoint, plans: StoreyPlans): string | null {
  for (const c of [...plans.columns].reverse()) if (insideOutline(p, c.outline)) return c.id;
  for (const b of [...plans.beams].reverse()) if (insideOutline(p, b.outline)) return b.id;
  return null;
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
