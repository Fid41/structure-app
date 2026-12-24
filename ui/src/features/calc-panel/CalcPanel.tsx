import { Button } from "../../components/Button";
import { StatusBadge } from "../../components/StatusBadge";
import { isFailing } from "./grouping";
import { resultText, stepText } from "./plainText";
import { StepList, useCopy } from "./StepList";
import { StepRow } from "./StepRow";
import { BeamDiagrams } from "./BeamDiagrams";
import { ResultSummary } from "./ResultSummary";
import type { CalcStep, DesignResult, DiagramData, SectionSummary, Suggestion } from "./types";

export interface CalcPanelProps {
  elementId: string;
  /** Code badge text, e.g. "BS 8110". */
  codeLabel: string;
  result: DesignResult;
  /** Designed sections (bars, links) for the summary line, when the caller has them. */
  sections?: readonly SectionSummary[];
  /** Analysis envelopes for the BMD/SFD, when the caller has them. */
  analysis?: DiagramData;
  /** Design warnings (not failures), shown with the failures (spec 18). */
  warnings?: readonly string[];
  /** Called when a suggestion button is pressed. The caller opens the edit; nothing is applied here. */
  onSuggestion?: (suggestion: Suggestion) => void;
  /** Called by "Export PDF"; the button is shown only when given. */
  onExportPdf?: () => void;
}

/** Renders one element's DesignResult (spec 05 §2): failures first, then grouped steps. */
export function CalcPanel({
  elementId,
  codeLabel,
  result,
  sections,
  analysis,
  warnings = [],
  onSuggestion,
  onExportPdf,
}: CalcPanelProps) {
  const copy = useCopy();
  const copyStep = (step: CalcStep) => copy(stepText(step), "step");
  const failures = result.steps.filter(isFailing);
  const unmatched = result.suggestions.filter((s) => s.check_ids.length === 0);

  return (
    <div className="flex flex-col gap-3 text-text">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="font-mono text-sm font-semibold">{elementId}</h3>
        <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
          {codeLabel}
        </span>
        <StatusBadge status={result.status} />
        <Button
          variant="ghost"
          className="ml-auto"
          onClick={() => copy(resultText(elementId, codeLabel, result), "all steps")}
        >
          Copy all
        </Button>
        {onExportPdf && (
          <Button variant="secondary" onClick={onExportPdf}>
            Export PDF
          </Button>
        )}
      </header>

      <ResultSummary result={result} sections={sections} />

      {analysis && <BeamDiagrams analysis={analysis} />}

      {warnings.length > 0 && (
        <section aria-label="Warnings" className="flex flex-col gap-1">
          <h4 className="text-xs font-semibold tracking-wide uppercase">
            <span aria-hidden="true" className="text-status-warn-text">
              ⚠{" "}
            </span>
            Warnings ({warnings.length})
          </h4>
          <ul className="flex flex-col gap-1 text-sm">
            {warnings.map((w) => (
              <li key={w} className="border-l-2 border-status-out-of-date pl-2">
                <span className="sr-only">Warning: </span>
                {w}
              </li>
            ))}
          </ul>
        </section>
      )}

      {failures.length > 0 || unmatched.length > 0 ? (
        <section aria-label="Failures" className="flex flex-col gap-2">
          <h4 className="text-xs font-semibold tracking-wide text-status-fail-text uppercase">
            <span aria-hidden="true">✗ </span>Failures ({failures.length})
          </h4>
          <ul className="flex flex-col gap-2">
            {failures.map((step) => (
              <li key={step.id} className="flex flex-col gap-1">
                <ul>
                  <StepRow step={step} onCopy={copyStep} />
                </ul>
                <Suggestions
                  suggestions={result.suggestions.filter((s) => s.check_ids.includes(step.id))}
                  onSuggestion={onSuggestion}
                />
              </li>
            ))}
          </ul>
          {unmatched.length > 0 && (
            <Suggestions suggestions={unmatched} onSuggestion={onSuggestion} />
          )}
        </section>
      ) : (
        <p className="text-sm text-status-ok-text">
          <span aria-hidden="true">✓ </span>All checks pass
        </p>
      )}

      <StepList steps={result.steps} onCopy={copyStep} />
    </div>
  );
}

function Suggestions({
  suggestions,
  onSuggestion,
}: {
  suggestions: Suggestion[];
  onSuggestion: ((suggestion: Suggestion) => void) | undefined;
}) {
  if (suggestions.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5 pl-2.5">
      {suggestions.map((suggestion) => (
        <Button
          key={`${suggestion.field}:${String(suggestion.proposed_value)}:${suggestion.message}`}
          className="h-auto min-h-8 py-1 text-left text-xs"
          disabled={!onSuggestion}
          onClick={() => onSuggestion?.(suggestion)}
        >
          {suggestion.message}
        </Button>
      ))}
    </div>
  );
}
