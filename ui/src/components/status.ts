/** Element status values — architecture-context.md §3. */
export const ELEMENT_STATUSES = [
  "pass",
  "fail",
  "out_of_date",
  "not_designed",
  "override_fail",
] as const;

export type ElementStatus = (typeof ELEMENT_STATUSES)[number];
