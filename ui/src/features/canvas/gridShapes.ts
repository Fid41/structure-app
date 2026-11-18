// Screen-space shapes of the grids (spec 09 step 3b): lines, bubbles at both ends and
// dimension rows outside the bubbles. World points, directions, text angles and every text
// come from the engine; this only places them on screen with fixed pixel distances, so
// bubbles and text keep their size at any zoom (founder, unit 3.5). Hidden grids (model tree
// eye toggle) are skipped; a selected grid, or a selected single line ("G1:B", unit 3.5d), is
// flagged for the accent colour (unit 3.5c).
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import {
  offsetAlong,
  screenRotation,
  worldToScreen,
  type PlanVector,
  type ScreenPoint,
  type ViewTransform,
} from "./transform";

type GridView = GridsStoreysView["grids"][number];

// Layout in screen pixels (drawing style, not engineering values).
export const BUBBLE_RADIUS_px = 11;
export const BUBBLE_GAP_px = 4; // line end to bubble edge
export const DIMENSION_GAP_px = 12; // bubble edge to the first dimension line
export const DIMENSION_ROW_PITCH_px = 26; // between dimension rows
export const DIMENSION_TICK_px = 5; // half length of the tick at each anchor
export const DIMENSION_TEXT_GAP_px = 3; // dimension line to its text
export const LABEL_FONT_px = 11;
export const DIMENSION_FONT_px = 10;
/** Grid lines: thin dash-dot chain line (dash, gap, dot, gap) in px. */
export const GRID_LINE_DASH_px = [12, 4, 2, 4];
export const GRID_LINE_WIDTH_px = 1;
/** The selected grid (model tree): accent colour, this width. */
export const SELECTED_GRID_LINE_WIDTH_px = 2;
/** Room for bubbles and two dimension rows around the extent when fitting. */
export const FIT_MARGIN_px =
  BUBBLE_GAP_px +
  2 * BUBBLE_RADIUS_px +
  DIMENSION_GAP_px +
  DIMENSION_ROW_PITCH_px +
  DIMENSION_TEXT_GAP_px +
  DIMENSION_FONT_px +
  12;

export interface LineShape {
  key: string;
  selected: boolean;
  points: [number, number, number, number];
}

export interface BubbleShape {
  key: string;
  selected: boolean;
  centre: ScreenPoint;
  label: string;
}

export interface DimensionShape {
  key: string;
  /** The dimension line from the first to the last anchor. */
  points: [number, number, number, number];
  ticks: [number, number, number, number][];
  texts: { key: string; at: ScreenPoint; text: string; rotation: number; width: number }[];
}

export interface GridShapes {
  lines: LineShape[];
  bubbles: BubbleShape[];
  dimensions: DimensionShape[];
}

function negate(v: PlanVector): PlanVector {
  return { x: -v.x, y: -v.y };
}

function distance(a: ScreenPoint, b: ScreenPoint): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

function gridShapes(
  grid: GridView,
  t: ViewTransform,
  gridSelected: boolean,
  selectedLines: readonly string[],
  out: GridShapes,
): void {
  for (const line of grid.lines) {
    const selected = gridSelected || selectedLines.includes(`${grid.id}:${line.label}`);
    const start = worldToScreen(t, line.start);
    const end = worldToScreen(t, line.end);
    const key = `${grid.id}.${line.label}`;
    out.lines.push({ key, selected, points: [start.x, start.y, end.x, end.y] });
    const centre_px = BUBBLE_GAP_px + BUBBLE_RADIUS_px;
    out.bubbles.push(
      {
        key: `${key}.start`,
        centre: offsetAlong(start, negate(line.direction), centre_px),
        label: line.label,
        selected,
      },
      {
        key: `${key}.end`,
        centre: offsetAlong(end, line.direction, centre_px),
        label: line.label,
        selected,
      },
    );
  }
  for (const row of grid.dimensions) {
    const away_px =
      BUBBLE_GAP_px + 2 * BUBBLE_RADIUS_px + DIMENSION_GAP_px + row.row * DIMENSION_ROW_PITCH_px;
    const anchors = row.points.map((p) => offsetAlong(worldToScreen(t, p), row.outward, away_px));
    const first = anchors[0];
    const last = anchors[anchors.length - 1];
    if (first === undefined || last === undefined) continue;
    const key = `${grid.id}.${row.axis}.${row.kind}`;
    const ticks = anchors.map((a): [number, number, number, number] => {
      const from = offsetAlong(a, row.outward, -DIMENSION_TICK_px);
      const to = offsetAlong(a, row.outward, DIMENSION_TICK_px);
      return [from.x, from.y, to.x, to.y];
    });
    const texts = row.texts.flatMap((text, i) => {
      const a = anchors[i];
      const b = anchors[i + 1];
      if (a === undefined || b === undefined) return [];
      const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const at = offsetAlong(middle, row.outward, DIMENSION_TEXT_GAP_px + DIMENSION_FONT_px / 2);
      return [
        {
          key: `${key}.${i}`,
          at,
          text,
          rotation: screenRotation(row.text_angle_deg),
          width: distance(a, b),
        },
      ];
    });
    out.dimensions.push({ key, points: [first.x, first.y, last.x, last.y], ticks, texts });
  }
}

/** Every visible grid of the view as screen shapes under the transform `t`. */
export function allGridShapes(
  view: GridsStoreysView | null,
  t: ViewTransform,
  selectedGridIds: readonly string[] = [],
  selectedLineIds: readonly string[] = [],
): GridShapes {
  const out: GridShapes = { lines: [], bubbles: [], dimensions: [] };
  for (const grid of view?.grids ?? []) {
    if (grid.visible) {
      gridShapes(grid, t, selectedGridIds.includes(grid.id), selectedLineIds, out);
    }
  }
  return out;
}
