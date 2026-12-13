// Display grouping of calc steps (spec 05 §2, founder review): Sizing (foundations, spec 22) ·
// Geometry · Analysis · Flexure · Shear · Deflection · Detailing, then any other group in the
// order it first appears.
import type { CalcStep } from "./types";

export const GROUP_ORDER = [
  "sizing",
  "geometry",
  "analysis",
  "flexure",
  "shear",
  "deflection",
  "detailing",
] as const;

export interface StepGroup {
  name: string;
  steps: CalcStep[];
}

export function groupSteps(steps: readonly CalcStep[]): StepGroup[] {
  const byName = new Map<string, CalcStep[]>();
  for (const step of steps) {
    const list = byName.get(step.group) ?? [];
    list.push(step);
    byName.set(step.group, list);
  }
  const known: string[] = GROUP_ORDER.filter((name) => byName.has(name));
  const others = [...byName.keys()].filter((name) => !known.includes(name));
  return [...known, ...others].map((name) => ({ name, steps: byName.get(name) ?? [] }));
}

export function groupLabel(name: string): string {
  return name ? name.charAt(0).toUpperCase() + name.slice(1) : "Other";
}

const LOCATION_LABELS: [RegExp, (m: RegExpExecArray) => string][] = [
  [/^span(\d+)-(left|right)$/, (m) => `Span ${m[1] ?? ""}, ${m[2] ?? ""} end`],
  [/^span(\d+)$/, (m) => `Span ${m[1] ?? ""}`],
  [/^support([A-Z0-9]+)$/, (m) => `Support ${m[1] ?? ""}`],
  // slabs (spec 19): as the engine's PDF labels (reports/grouping.py)
  [/^x_span$/, () => "Short span (lx)"],
  [/^y_span$/, () => "Long span (ly)"],
  [/^edge_([\w+]+)_cantilever$/, (m) => `Edge ${m[1] ?? ""}, cantilever`],
  [/^edge_([\w+]+)_uplift$/, (m) => `Back span uplift (${m[1] ?? ""})`],
  [/^edge_([\w+]+)$/, (m) => `Edge ${m[1] ?? ""}`],
  [/^arrangement(\d+)$/, (m) => `Arrangement ${m[1] ?? ""}`],
  [/^assumption$/, () => "Assumptions"],
];

/**
 * The section a step belongs to, from its id `<element>.<id>.<group>.<location>.<key>`:
 * "span1" → "Span 1", "supportB" → "Support B", "span1-left" → "Span 1, left end".
 * A name in `names` (e.g. storey id → storey name) wins. Null when the id has no location part.
 */
export function stepLocation(
  step: CalcStep,
  names?: Readonly<Record<string, string>>,
): string | null {
  const parts = step.id.split(".");
  if (parts.length < 5 || parts[2] !== step.group) return null;
  const location = parts[3] ?? "";
  return names?.[location] ?? locationLabel(location);
}

/** Engine location name as shown: "span1" → "Span 1", "supportB" → "Support B". */
export function locationLabel(location: string): string {
  for (const [pattern, label] of LOCATION_LABELS) {
    const match = pattern.exec(location);
    if (match) return label(match);
  }
  return location;
}

export function isFailing(step: CalcStep): boolean {
  return step.check?.status === "fail";
}
