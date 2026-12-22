// Where the engine's views go on the viewer's sheet (spec 26 step 2, unit 6.4a-2): one under
// the other, each from its engine bounds (paper mm, y up), with its title above. Display layout
// only: every item keeps the engine's paper position inside its view; the printed sheet with
// its title block comes from the engine in unit 6.5.
import type { Extent } from "../canvas/transform";
import type { Drawing, SheetItem, SheetView } from "./drawingsStore";

/** Viewer layout values (paper mm), not engineering values. */
export const SHEET_MARGIN_mm = 10;
export const VIEW_GAP_mm = 15;
export const VIEW_TITLE_mm = 3.5; // title text height
export const VIEW_TITLE_GAP_mm = 4; // from the title's baseline to the view's top

export interface PlacedView {
  view: SheetView;
  /** Sheet point = paper point + (dx, dy). */
  dx: number;
  dy: number;
  /** The title's baseline point (sheet mm). */
  title: { x: number; y: number };
}

export interface SheetLayout {
  views: PlacedView[];
  /** The paper (white) behind every view, margins included. */
  paper: Extent;
  /** The view titles' baseline below their top (Konva), from the engine's font metrics. */
  titleBaselineFromTop_mm: number;
}

/** Konva (lineHeight 1) draws a text's baseline (ascent − descent)/2 + size/2 below its top,
 * with the font's own ascent and descent; the engine sends them for the PDF font, the same
 * Inter the sheet draws in. */
export const baselineFromTop = (size: number, ascent: number, descent: number) =>
  (ascent - descent) / 2 + size / 2;

/** The view titles are the viewer's own text: scale the metrics the engine sent for the
 * drawing's texts (one font) to the title size; a drawing without texts has no title metrics
 * and its titles sit on the size alone. */
function titleBaseline(drawing: Drawing): number {
  for (const item of drawing.views.flatMap((v) => v.items))
    if (item.type === "text") {
      const k = VIEW_TITLE_mm / item.height_mm;
      return baselineFromTop(VIEW_TITLE_mm, item.ascent_mm * k, item.descent_mm * k);
    }
  return VIEW_TITLE_mm;
}

export function layoutSheet(drawing: Drawing): SheetLayout {
  const views: PlacedView[] = [];
  let top = 0; // sheet y of the next title's top; views go downwards (y up)
  let width = 0;
  for (const view of drawing.views) {
    const [x0, y0, x1, y1] = view.bounds;
    const baseline = top - VIEW_TITLE_mm;
    const viewTop = baseline - VIEW_TITLE_GAP_mm;
    views.push({ view, dx: -x0, dy: viewTop - y1, title: { x: 0, y: baseline } });
    top = viewTop - (y1 - y0) - VIEW_GAP_mm;
    width = Math.max(width, x1 - x0);
  }
  const bottom = views.length > 0 ? top + VIEW_GAP_mm : 0;
  return {
    views,
    paper: {
      min_x_mm: -SHEET_MARGIN_mm,
      min_y_mm: bottom - SHEET_MARGIN_mm,
      max_x_mm: width + SHEET_MARGIN_mm,
      max_y_mm: SHEET_MARGIN_mm,
    },
    titleBaselineFromTop_mm: titleBaseline(drawing),
  };
}

/** A bar label (the only items picked on the sheet): its id has a "label" part
 * ("label:supportB:top:1", "section:supportB:label:supportB:top:1"). */
export function isLabel(item: SheetItem): boolean {
  return item.type === "text" && `:${item.id}:`.includes(":label:");
}

/** "A–A 1:20" */
export function viewTitle(view: SheetView): string {
  return `${view.title} 1:${view.scale}`;
}
