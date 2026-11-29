/** Element status values — architecture-context.md §3. */
export const ELEMENT_STATUSES = [
  "pass",
  "fail",
  "out_of_date",
  "not_designed",
  "override_fail",
] as const;

export type ElementStatus = (typeof ELEMENT_STATUSES)[number];

/** Glyph and word of each status (ui-context.md §2: never colour alone). */
export const STATUS_TEXT: Record<ElementStatus, { glyph: string; label: string }> = {
  pass: { glyph: "✓", label: "Pass" },
  fail: { glyph: "✗", label: "Fail" },
  out_of_date: { glyph: "⟳", label: "Out of date" },
  not_designed: { glyph: "–", label: "Not designed" },
  override_fail: { glyph: "✗", label: "Override fail" },
};
