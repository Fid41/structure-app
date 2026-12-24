import { locationLabel, stepLocation } from "./grouping";
import type { CalcStep, DesignResult, SectionSummary } from "./types";

// Sagging sections carry bottom bars, hogging sections top bars (labelling only).
const ROWS: { kind: SectionSummary["kind"]; label: string }[] = [
  { kind: "sagging", label: "Bottom bars" },
  { kind: "hogging", label: "Top bars" },
  { kind: "shear", label: "Links" },
];

const NONE_FITS = "none fits";

/** "Span 2 (bottom, nominal)" for a span that never sags (engine flag), else "Span 2". */
function sectionLabel(section: SectionSummary): string {
  const label = locationLabel(section.location);
  return section.nominal ? `${label} (bottom, nominal)` : label;
}

/** One line per kind: "Span 1 3Y20 · Span 3 3Y20". Engine strings only. */
export function sectionLine(sections: readonly SectionSummary[], kind: SectionSummary["kind"]) {
  return sections
    .filter((s) => s.kind === kind)
    .map((s) => `${sectionLabel(s)} ${s.reinforcement || NONE_FITS}`)
    .join(" · ");
}

interface ResultSummaryProps {
  result: DesignResult;
  sections?: readonly SectionSummary[];
}

/** Bars per section, links and max utilisation, under the calc panel header. */
export function ResultSummary({ result, sections = [] }: ResultSummaryProps) {
  const governing: CalcStep | undefined = result.steps.find(
    (s) => s.id === result.governing_step_id,
  );
  const failing = governing?.check?.status === "fail";
  const rows = ROWS.map((row) => ({
    label: row.label,
    text: sectionLine(sections, row.kind),
  })).filter((row) => row.text !== "");
  if (rows.length === 0 && !result.max_utilisation_text) return null;
  return (
    <dl
      aria-label="Results summary"
      className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded border border-border p-2 text-xs"
    >
      {rows.map((row) => (
        <div key={row.label} className="contents">
          <dt className="text-text-muted">{row.label}</dt>
          <dd className="font-mono">{row.text}</dd>
        </div>
      ))}
      {result.max_utilisation_text && (
        <div className="contents">
          <dt className="text-text-muted">Max utilisation (strength)</dt>
          <dd className={failing ? "text-status-fail-text" : "text-text"}>
            <span className="font-mono">{result.max_utilisation_text}</span>
            {failing && (
              <>
                <span aria-hidden="true"> ✗</span>
                <span className="sr-only"> (fails)</span>
              </>
            )}
            {governing && (
              <span className="text-text-muted">
                {" "}
                — {governing.title}
                {stepLocation(governing) ? ` (${stepLocation(governing) ?? ""})` : ""}
              </span>
            )}
          </dd>
        </div>
      )}
    </dl>
  );
}
