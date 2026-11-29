// Pure helpers of the model check UI (spec 12 step 2): whether Analyse may run, the
// elements to mark on the plan, and the element ids of an issue. Display decisions only;
// every rule, message and box comes from the engine.
import type { Issue, ValidationReport } from "./validationStore";

export type Severity = Issue["severity"];

const plural = (n: number, word: string) => `${String(n)} ${word}${n === 1 ? "" : "s"}`;

export interface AnalyseGate {
  /** Analysis must not run (errors, no check yet, or a check older than the model). */
  blocked: boolean;
  reason: string;
}

/** Analyse is blocked while the latest check has errors (spec 12 §2); warnings allow it.
 * Analysis itself arrives in spec 15, so the button stays disabled with this reason. */
export function analyseGate(report: ValidationReport | null, stale: boolean): AnalyseGate {
  if (report === null) return { blocked: true, reason: "Validate the model first" };
  if (stale)
    return { blocked: true, reason: "The model changed since the last check: validate again" };
  if (report.error_count > 0)
    return {
      blocked: true,
      reason: `${plural(report.error_count, "error")}: fix them before analysing (see Model check)`,
    };
  const warnings = report.warning_count > 0 ? ` (${plural(report.warning_count, "warning")})` : "";
  return { blocked: false, reason: `Ready to analyse${warnings}; analysis comes in spec 15` };
}

const ELEMENT_PREFIX = "element:";

/** The element ids an issue is about, as the engine named them. */
export function issueElementIds(issue: Issue): string[] {
  return issue.select_keys
    .filter((k) => k.startsWith(ELEMENT_PREFIX))
    .map((k) => k.slice(ELEMENT_PREFIX.length));
}

/** Elements to mark on the plan of `storeyId`: issues on that storey (or the whole
 * building); an error wins over a warning. */
export function issueMarks(
  report: ValidationReport | null,
  storeyId: string | null,
): ReadonlyMap<string, Severity> {
  const marks = new Map<string, Severity>();
  for (const issue of report?.issues ?? []) {
    if (issue.storey_id !== null && issue.storey_id !== storeyId) continue;
    for (const id of issueElementIds(issue)) {
      if (marks.get(id) !== "error") marks.set(id, issue.severity);
    }
  }
  return marks;
}

export const SEVERITY_GLYPH: Record<Severity, string> = { error: "✗", warning: "⚠" };
export const SEVERITY_WORD: Record<Severity, string> = { error: "Error", warning: "Warning" };
