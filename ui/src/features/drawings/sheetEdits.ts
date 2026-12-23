// Moving labels and dimension figures on the sheet (spec 26 step 2, unit 6.4b-2): finding the
// movable item under the pointer, the preview while dragging and the command sent on release.
// Display geometry only (paper mm, y up): the engine stores the move, applies it and checks it
// for clashes; a dimension's value is never edited.
import type { components } from "../../api/generated/schema";
import type { Drawing, SheetItem } from "./drawingsStore";
import { isLabel, type PlacedView } from "./sheetLayout";

type Command =
  components["schemas"]["MoveDrawingLabel"] | components["schemas"]["MoveDrawingDimension"];
type TextItem = Extract<SheetItem, { type: "text" }>;
type DimensionItem = Extract<SheetItem, { type: "dimension" }>;
export type Movable = TextItem | DimensionItem;
type Point = readonly [number, number];

/** Viewer values, not engineering values: an arrow-key nudge (Shift: the larger one). */
export const NUDGE_mm = 0.5;
export const NUDGE_LARGE_mm = 5;

const ANCHOR_SHARE = { start: 0, middle: 0.5, end: 1 } as const;

/** A point in the text's own frame: along its baseline and up from it. */
function local(p: Point, origin: Point, angleDeg: number): Point {
  const a = (-angleDeg * Math.PI) / 180;
  const [x, y] = [p[0] - origin[0], p[1] - origin[1]];
  return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
}

function hits(item: Movable, p: Point): boolean {
  if (item.type === "text") {
    const [x, y] = local(p, item.at, item.angle_deg);
    const start = -item.width_mm * ANCHOR_SHARE[item.anchor];
    return x >= start && x <= start + item.width_mm && y >= -item.descent_mm && y <= item.ascent_mm;
  }
  const [x, y] = local(p, item.text_at, item.text_angle_deg);
  const half = (item.text_ascent_mm + item.text_descent_mm) / 2;
  return Math.abs(x) <= item.text_width_mm / 2 && Math.abs(y) <= half;
}

const movable = (item: SheetItem): item is Movable =>
  (item.type === "text" && isLabel(item)) || item.type === "dimension";

/** The movable item (bar label or dimension figure) under a sheet point, with its view. */
export function itemAt(
  views: readonly PlacedView[],
  sheet: Point,
): { item: Movable; view: PlacedView } | null {
  for (const view of views) {
    const p: Point = [sheet[0] - view.dx, sheet[1] - view.dy];
    const item = view.view.items.find((i): i is Movable => movable(i) && hits(i, p));
    if (item) return { item, view };
  }
  return null;
}

/** Unit vectors along a dimension line (start → end) and to its left (the offset side). */
function axes(item: DimensionItem): { along: Point; left: Point } {
  const [x0, y0] = item.line[0] ?? [0, 0];
  const [x1, y1] = item.line[1] ?? [1, 0];
  const length = Math.hypot(x1 - x0, y1 - y0) || 1;
  const along: Point = [(x1 - x0) / length, (y1 - y0) / length];
  return { along, left: [-along[1], along[0]] };
}

const dot = (a: Point, b: Point) => a[0] * b[0] + a[1] * b[1];
const add = (p: Point, d: Point, k = 1): [number, number] => [p[0] + d[0] * k, p[1] + d[1] * k];

/** The item drawn `delta` (paper mm) further on: a label moves; a dimension's line moves by the
 * part across it and its figure by all of it. */
export function shifted(item: Movable, delta: Point): Movable {
  if (item.type === "text") return { ...item, at: add(item.at, delta) };
  const { left } = axes(item);
  const across = dot(delta, left);
  return {
    ...item,
    line: item.line.map((p) => add(p, left, across)),
    ticks: item.ticks.map((tick) => tick.map((p) => add(p, left, across))),
    text_at: add(item.text_at, delta),
  };
}

/** The command for moving the item `delta` further: the stored move at the view's scale plus
 * the drag (unit 6.5a: a move belongs to the scale it was made at; none stored = the view's
 * default scale). */
export function moveCommand(drawing: Drawing, item: Movable, delta: Point): Command {
  const view = drawing.views.find((v) => v.items.some((i) => i.id === item.id));
  const here = (m: { scale?: number | null }) => (m.scale ?? view?.default_scale) === view?.scale;
  if (item.type === "text") {
    const stored = drawing.label_moves.find((m) => m.item_id === item.id && here(m));
    return {
      type: "move_drawing_label",
      drawing_id: drawing.id,
      item_id: item.id,
      dx_mm: round((stored?.dx_mm ?? 0) + delta[0]),
      dy_mm: round((stored?.dy_mm ?? 0) + delta[1]),
    };
  }
  const stored = drawing.dimension_moves.find((m) => m.item_id === item.id && here(m));
  const { along, left } = axes(item);
  return {
    type: "move_drawing_dimension",
    drawing_id: drawing.id,
    item_id: item.id,
    offset_mm: round((stored?.offset_mm ?? 0) + dot(delta, left)),
    along_mm: round((stored?.along_mm ?? 0) + dot(delta, along)),
  };
}

/** Paper mm to 0.01 (as the engine sends positions). */
const round = (value: number) => Math.round(value * 100) / 100;

/** The nudge for an arrow key (paper, y up), or null for any other key. */
export function nudge(key: string, large: boolean): Point | null {
  const step = large ? NUDGE_LARGE_mm : NUDGE_mm;
  const steps: Record<string, Point> = {
    ArrowLeft: [-step, 0],
    ArrowRight: [step, 0],
    ArrowUp: [0, step],
    ArrowDown: [0, -step],
  };
  return steps[key] ?? null;
}
