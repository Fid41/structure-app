// Plan labels by zoom (plan-label cleanup, founder 2026-12-24). Display only: the text is
// the engine's (label_text, size_text, note_text); this module only chooses, at the current
// zoom, which parts of it to show and whether there is room to show it at all.
//
// Each element offers its label from the richest form down: name + status glyph + size +
// note ("B1 ✓ 230×450"), name + glyph ("B1 ✓"), name ("B1"). The richest form that fits the
// element's room and overlaps nothing already placed is shown; if none does, the label is
// hidden, never drawn on top. Room: beams and walls their length on screen, slabs the width
// of their panel, columns and footings no limit (their size text is separate). Labels are
// placed in priority order (founder): selected (always shown, in full) → design fail (✗) →
// model-check errors → warnings (⚠) → columns → beams and walls → slabs → footings. A label
// also counts as overlapping when it crosses another member's outline. Column sizes show
// only when the column is at least COLUMN_SIZE_MIN_px wide on screen, or selected.
import {
  BADGE_GAP_px,
  CHAR_WIDTH_ratio,
  ELEMENT_LABEL_FONT_px,
  labelAnchor,
  labelBoxes,
  type IssueMarks,
  type LabelItem,
} from "./ElementLayer";
import { foundationLabel } from "./foundations";
import { overlaps, type Box } from "./labelSpace";
import { elementLabel, type StoreyPlans } from "./placement";
import { worldToScreen, type ViewTransform, type WorldPoint } from "./transform";

/** Column sizes from this screen width (display value, founder). */
export const COLUMN_SIZE_MIN_px = 40;
/** Space kept clear at each end of a beam's or wall's room (display value). */
const ROOM_MARGIN_px = 8;
const CELL_px = 64; // grid index cell
const COLUMN_GAP_px = 6; // a column label clear of its outline (display value)
const emptyBox: Box = { x0: 0, y0: 0, x1: 0, y1: 0 };

type Plan = LabelItem["plan"];

export interface PlacedLabel extends LabelItem {
  /** The label in full (the hover text when it is shortened). */
  full: string;
}

export interface PlanLabels {
  labels: PlacedLabel[];
  /** Elements whose label is hidden or shortened: id → its full label (hover text). */
  short: Map<string, string>;
}

interface Candidate {
  id: string;
  rank: number;
  order: number;
  /** Forms from the richest down; the first is the full label. */
  forms: string[];
  room: number;
  /** Where the label may go, tried in order for each form (columns have several places). */
  places: ((text: string) => LabelItem)[];
  /** The member's own outline on screen (its label may lie on it). */
  own: Segment[];
  /** A column's size, drawn next to its name on the side away from the column. */
  size?: string;
  /** A column's centre on screen (which side of it the name went). */
  centre?: { x: number; y: number };
  /** The full text on hover when the label is shortened or hidden (a column's with its size). */
  hover?: string;
}

type Segment = [{ x: number; y: number }, { x: number; y: number }];

const join = (parts: readonly (string | null)[]) => parts.filter((p) => p !== null).join(" ");
const width = (text: string) => text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio;

/** Centre x of a column's size text: under a corner name, its inner edge on the name's. */
function besideName(name: LabelItem, text: string, columnX: number): number {
  const shift = (width(text) - width(name.text)) / 2;
  if (Math.abs(name.x - columnX) < 0.5) return name.x;
  return name.x > columnX ? name.x + shift : name.x - shift;
}

/** Forms of a label from its parts: everything, then name + glyph, then the name. */
function forms(
  plan: { label_text: string } & Parameters<typeof elementLabel>[0],
  rest: (string | null)[],
) {
  const named = elementLabel(plan);
  return [...new Set([join([named, ...rest]), named, plan.label_text])];
}

function rankOf(plan: Plan, kind: number, selected: ReadonlySet<string>, marks: IssueMarks) {
  if (selected.has(plan.id)) return 0;
  if (plan.status === "fail" || plan.status === "override_fail") return 1;
  const mark = marks.get(plan.id);
  if (mark === "error") return 2;
  if (mark === "warning") return 3;
  return kind;
}

function ring(points: readonly WorldPoint[], t: ViewTransform): Segment[] {
  const s = points.map((p) => worldToScreen(t, p));
  return s.map((p, i) => [p, s[(i + 1) % s.length] ?? p] as Segment);
}

function lengthOf(points: readonly { x: number; y: number }[]): number {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  return Math.hypot(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
}

function candidates(
  plans: StoreyPlans,
  t: ViewTransform,
  showSizes: boolean,
  selected: ReadonlySet<string>,
  marks: IssueMarks,
): Candidate[] {
  const out: Candidate[] = [];
  const add = (c: Omit<Candidate, "order">) => out.push({ ...c, order: out.length });
  for (const c of plans.columns) {
    const corners = c.outline.map((p) => worldToScreen(t, p));
    const xs = corners.map((p) => p.x);
    const ys = corners.map((p) => p.y);
    const wide = Math.min(
      lengthOf([corners[0] ?? { x: 0, y: 0 }, corners[1] ?? { x: 0, y: 0 }]),
      lengthOf([corners[1] ?? { x: 0, y: 0 }, corners[2] ?? { x: 0, y: 0 }]),
    );
    const anchor = labelAnchor(c, t);
    const sizeShown = showSizes && (wide >= COLUMN_SIZE_MIN_px || selected.has(c.id));
    // Above, then the four corners (clear of beams on the grid lines), then below.
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const half = ELEMENT_LABEL_FONT_px / 2;
    const above = y0 - COLUMN_GAP_px - half;
    const below = y1 + COLUMN_GAP_px + half;
    const cx = (x0 + x1) / 2;
    // the label's box takes in its model-check badge on both sides (as `labelBoxes`)
    const badge = marks.has(c.id) ? ELEMENT_LABEL_FONT_px + BADGE_GAP_px : 0;
    const place = (x: (w: number) => number, y: number) => (text: string) => ({
      ...anchor.label(text),
      x: x(width(text) + 2 * badge),
      y,
    });
    add({
      id: c.id,
      rank: rankOf(c, 4, selected, marks),
      forms: forms(c, []),
      room: Infinity,
      places: [
        place(() => cx, above),
        place((w) => x1 + COLUMN_GAP_px + w / 2, above),
        place((w) => x0 - COLUMN_GAP_px - w / 2, above),
        place((w) => x1 + COLUMN_GAP_px + w / 2, below),
        place((w) => x0 - COLUMN_GAP_px - w / 2, below),
        place(() => cx, below),
      ],
      own: ring(c.outline, t),
      size: sizeShown ? c.size_text : undefined,
      centre: { x: cx, y: (y0 + y1) / 2 },
      hover: showSizes ? join([elementLabel(c), c.size_text]) : undefined, // sizes off: none on hover
    });
  }
  for (const m of [...plans.beams, ...plans.walls]) {
    const outline = "outline" in m ? m.outline : m.outlines.flat();
    const ends = "start" in m ? [m.start, m.end] : m.points;
    const along = lengthOf(ends.map((p) => worldToScreen(t, p)));
    const anchor = labelAnchor(m, t);
    add({
      id: m.id,
      rank: rankOf(m, 5, selected, marks),
      forms: forms(m, [showSizes ? m.size_text : null, m.note_text]),
      room: along - 2 * ROOM_MARGIN_px,
      places: [(text) => anchor.label(text)],
      own: ring(outline, t),
    });
  }
  for (const s of plans.slabs) {
    if (s.label_point === null || s.polygon === null) continue;
    const anchor = labelAnchor(s, t);
    const xs = s.polygon.map((p) => worldToScreen(t, p).x);
    add({
      id: s.id,
      rank: rankOf(s, 6, selected, marks),
      forms: forms(s, [showSizes ? s.size_text : null, s.note_text ?? s.type_text]),
      room: Math.max(...xs) - Math.min(...xs) - 2 * ROOM_MARGIN_px,
      places: [(text) => anchor.label(text)],
      own: [],
    });
  }
  for (const f of plans.foundations) {
    const anchor = labelAnchor(f, t);
    const full = foundationLabel(elementLabel(f), f);
    add({
      id: f.id,
      rank: rankOf(f, 7, selected, marks),
      forms: [...new Set([full, elementLabel(f), f.label_text])],
      room: Infinity,
      places: [(text) => anchor.label(text)],
      own: [], // dashed footprints never block a label (only columns, beams, walls)
    });
  }
  return out;
}

/** A screen grid of boxes and member segments, so overlap tests stay cheap when panning. */
interface Cell {
  boxes: Box[];
  segments: { s: Segment; id: string }[];
  areas: { ring: Segment[]; id: string }[];
}

class Board {
  private cells = new Map<number, Cell>();

  // a cell's number from its grid position (plans stay far below ±2^20 cells)
  private static key(x: number, y: number): number {
    return (x + 1_048_576) * 2_097_152 + (y + 1_048_576);
  }

  /** Calls `visit` for each cell the box touches; stops when it returns false. */
  private each(b: Box, make: boolean, visit: (c: Cell) => boolean): boolean {
    const gx1 = Math.floor(b.x1 / CELL_px);
    const gy0 = Math.floor(b.y0 / CELL_px);
    const gy1 = Math.floor(b.y1 / CELL_px);
    for (let x = Math.floor(b.x0 / CELL_px); x <= gx1; x++)
      for (let y = gy0; y <= gy1; y++) {
        const k = Board.key(x, y);
        let c = this.cells.get(k);
        if (c === undefined) {
          if (!make) continue;
          c = { boxes: [], segments: [], areas: [] };
          this.cells.set(k, c);
        }
        if (!visit(c)) return false;
      }
    return true;
  }

  addBox(b: Box): void {
    this.each(b, true, (c) => c.boxes.push(b) > 0);
  }

  /** A member's outline: its edges, and its inside (a label within it lies on the member). */
  addMember(ring: Segment[], id: string): void {
    if (ring.length === 0) return;
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const s of ring) {
      const box = {
        x0: Math.min(s[0].x, s[1].x),
        y0: Math.min(s[0].y, s[1].y),
        x1: Math.max(s[0].x, s[1].x),
        y1: Math.max(s[0].y, s[1].y),
      };
      this.each(box, true, (c) => c.segments.push({ s, id }) > 0);
      [x0, y0] = [Math.min(x0, box.x0), Math.min(y0, box.y0)];
      [x1, y1] = [Math.max(x1, box.x1), Math.max(y1, box.y1)];
    }
    this.each({ x0, y0, x1, y1 }, true, (c) => c.areas.push({ ring, id }) > 0);
  }

  clear(b: Box, id: string): boolean {
    const mx = (b.x0 + b.x1) / 2;
    const my = (b.y0 + b.y1) / 2;
    return this.each(b, false, (c) => {
      for (const o of c.boxes) if (overlaps(o, b)) return false;
      for (const o of c.segments) if (o.id !== id && crosses(o.s, b)) return false;
      for (const o of c.areas) if (o.id !== id && inside(mx, my, o.ring)) return false;
      return true;
    });
  }
}

/** True when the point is inside the closed ring (even-odd rule). */
function inside(px: number, py: number, ring: readonly Segment[]): boolean {
  let within = false;
  for (const [a, b] of ring)
    if (a.y > py !== b.y > py && px < a.x + ((py - a.y) * (b.x - a.x)) / (b.y - a.y))
      within = !within;
  return within;
}

/** True when the segment passes through the box (Liang–Barsky). */
export function crosses([a, b]: Segment, box: Box): boolean {
  // quick reject: the segment's own box misses the label's
  if (Math.max(a.x, b.x) < box.x0 || Math.min(a.x, b.x) > box.x1) return false;
  if (Math.max(a.y, b.y) < box.y0 || Math.min(a.y, b.y) > box.y1) return false;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  let t0 = 0;
  let t1 = 1;
  const clip = (p: number, q: number): boolean => {
    if (p === 0) return q >= 0;
    const r = q / p;
    if (p < 0) t0 = Math.max(t0, r);
    else t1 = Math.min(t1, r);
    return t0 <= t1;
  };
  return (
    clip(-dx, a.x - box.x0) &&
    clip(dx, box.x1 - a.x) &&
    clip(-dy, a.y - box.y0) &&
    clip(dy, box.y1 - a.y)
  );
}

/** Which labels to draw at this zoom, and the full text of those hidden or shortened. */
export function placeLabels(
  plans: StoreyPlans,
  t: ViewTransform,
  showSizes: boolean,
  selected: ReadonlySet<string>,
  marks: IssueMarks,
): PlanLabels {
  const all = candidates(plans, t, showSizes, selected, marks);
  // a label's box takes in its model-check badge (✗ / ⚠ before the name)
  const boxOf = (item: LabelItem): Box => labelBoxes([item], marks)[0] ?? emptyBox;
  const board = new Board();
  // Member outlines (columns, beams, walls) take part in the overlap test: no label crosses
  // one or sits inside one.
  for (const c of all) board.addMember(c.own, c.id);
  const labels: PlacedLabel[] = [];
  const short = new Map<string, string>();
  const ordered = [...all].sort((a, b) => a.rank - b.rank || a.order - b.order);
  for (const c of ordered) {
    const full = c.forms[0] ?? "";
    const pick = (place: (text: string) => LabelItem, text: string) => {
      const item = place(text);
      const box = boxOf(item);
      return { item, box, ok: width(text) <= c.room && board.clear(box, c.id) };
    };
    const first = c.places[0];
    if (first === undefined) continue;
    let chosen: ReturnType<typeof pick> | null = null;
    if (c.rank === 0)
      chosen = pick(first, full); // selected: always shown, in full
    else
      search: for (const text of c.forms)
        for (const place of c.places) {
          const tried = pick(place, text);
          if (tried.ok) {
            chosen = tried;
            break search;
          }
        }
    const hover = c.hover ?? full;
    let whole = chosen !== null && chosen.item.text === full;
    if (chosen !== null) {
      board.addBox(chosen.box);
      labels.push({ ...chosen.item, full: hover });
    }
    if (c.hover !== undefined) {
      // a column: its size next to its name on the side away from the column, when zoomed
      // in (or selected) and clear
      let drawn = false;
      if (c.size !== undefined && chosen !== null) {
        const size: LabelItem = {
          ...chosen.item,
          key: `${c.id}-size`,
          name: "element-size",
          text: c.size,
          // lined up with the name's edge nearest the column, so it stays clear of the
          // beams the name stepped aside for
          x: besideName(chosen.item, c.size, c.centre?.x ?? chosen.item.x),
          y:
            chosen.item.y +
            (chosen.item.y < (c.centre?.y ?? 0) ? -1 : 1) * (ELEMENT_LABEL_FONT_px + 2),
        };
        const box = boxOf(size);
        drawn = c.rank === 0 || board.clear(box, c.id);
        if (drawn) {
          board.addBox(box);
          labels.push({ ...size, full: hover });
        }
      }
      whole = whole && drawn;
    }
    if (!whole) short.set(c.id, hover);
  }
  return { labels, short };
}
