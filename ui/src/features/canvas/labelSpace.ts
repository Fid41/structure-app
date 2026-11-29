// Screen space taken by plan labels (display only, spec 14 step 2c follow-up): an estimate of
// each label's box from its text, so load texts are placed clear of the element labels and
// their status glyphs, or hidden when no place is free. Widths use the same estimate as the
// issue badges (font size × characters × CHAR_WIDTH_ratio); wrapped labels (a fixed-width
// text box) count their lines with a slightly wider estimate, so a label is never assumed
// shorter than drawn.

export interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Character width for wrapping: wider than the badge estimate, so the line count is never
 * underestimated (an extra line only moves load text lower). */
export const WRAP_CHAR_WIDTH_ratio = 0.6;

/** Lines a text takes in a box `width_px` wide, wrapped at spaces and hyphens (greedy). */
export function wrappedLines(text: string, width_px: number, font_px: number): number {
  const char = font_px * WRAP_CHAR_WIDTH_ratio;
  const words = text.split(/(?<=[\s-])/);
  let lines = 1;
  let used = 0;
  for (const word of words) {
    const w = word.trimEnd().length * char;
    if (used > 0 && used + w > width_px) {
      lines += 1;
      used = word.length * char;
    } else used += word.length * char;
  }
  return lines;
}

/** The axis-aligned box of a text of `width` × `height` centred at (x, y), turned by
 * `rotation_deg` (screen). */
export function centredBox(
  x: number,
  y: number,
  width: number,
  height: number,
  rotation_deg = 0,
): Box {
  const a = (rotation_deg * Math.PI) / 180;
  const hw = (Math.abs(Math.cos(a)) * width + Math.abs(Math.sin(a)) * height) / 2;
  const hh = (Math.abs(Math.sin(a)) * width + Math.abs(Math.cos(a)) * height) / 2;
  return { x0: x - hw, y0: y - hh, x1: x + hw, y1: y + hh };
}

export function overlaps(a: Box, b: Box): boolean {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
}

/** The first candidate box that overlaps none of `taken`, or null (hide rather than overlap). */
export function firstFree<T extends { box: Box }>(
  candidates: readonly T[],
  taken: readonly Box[],
): T | null {
  return candidates.find((c) => taken.every((t) => !overlaps(c.box, t))) ?? null;
}
