import { ChevronDown, ChevronRight } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "../../components/Button";
import { StatusBadge } from "../../components/StatusBadge";
import { focusRing } from "../../components/styles";
import { useToast } from "../../components/toastContext";
import { useErrorStore } from "../errors/errorStore";
import { groupLabel, groupSteps, isFailing, stepLocation, type StepGroup } from "./grouping";
import { resultText, stepText } from "./plainText";
import { StepRow } from "./StepRow";
import { BeamDiagrams } from "./BeamDiagrams";
import { ResultSummary } from "./ResultSummary";
import type { AnalysisSummary, CalcStep, DesignResult, SectionSummary, Suggestion } from "./types";

export interface CalcPanelProps {
  elementId: string;
  /** Code badge text, e.g. "BS 8110". */
  codeLabel: string;
  result: DesignResult;
  /** Designed sections (bars, links) for the summary line, when the caller has them. */
  sections?: readonly SectionSummary[];
  /** Analysis envelopes for the BMD/SFD, when the caller has them. */
  analysis?: AnalysisSummary;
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
  onSuggestion,
  onExportPdf,
}: CalcPanelProps) {
  const toast = useToast();
  const reportError = useErrorStore((s) => s.report);

  function copy(text: string, what: string): void {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (!clipboard) {
      reportError("Calc panel", `Could not copy ${what}: clipboard unavailable`);
      return;
    }
    clipboard.writeText(text).then(
      () => toast({ tone: "info", message: `Copied ${what}` }),
      () => reportError("Calc panel", `Could not copy ${what}`),
    );
  }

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

      {failures.length > 0 || unmatched.length > 0 ? (
        <section aria-label="Failures" className="flex flex-col gap-2">
          <h4 className="text-xs font-semibold tracking-wide text-status-fail uppercase">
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
        <p className="text-sm text-status-pass">
          <span aria-hidden="true">✓ </span>All checks pass
        </p>
      )}

      {groupSteps(result.steps).map((group) => (
        <Group key={group.name} group={group} onCopy={copyStep} />
      ))}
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

function Group({ group, onCopy }: { group: StepGroup; onCopy: (step: CalcStep) => void }) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const failCount = group.steps.filter(isFailing).length;
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <section aria-label={groupLabel(group.name)} className="border-t border-border pt-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
        className={`flex w-full items-center gap-1.5 rounded text-left text-sm font-semibold ${focusRing}`}
      >
        <Chevron size={16} aria-hidden="true" />
        <span>{groupLabel(group.name)}</span>
        <span className="text-xs font-normal text-text-muted">({group.steps.length})</span>
        {failCount > 0 && (
          <span className="ml-auto text-xs font-normal text-status-fail">
            ✗ {failCount} failing
          </span>
        )}
      </button>
      {open && (
        <ul id={listId} className="mt-1 flex flex-col">
          {group.steps.map((step, index) => {
            const location = stepLocation(step);
            const previous = index > 0 ? stepLocation(group.steps[index - 1] as CalcStep) : null;
            return [
              location !== null && (index === 0 || location !== previous) && (
                <li
                  key={`${step.id}:location`}
                  className="mt-2 text-xs font-semibold text-text-muted"
                  role="presentation"
                >
                  {location}
                </li>
              ),
              <StepRow key={step.id} step={step} onCopy={onCopy} />,
            ];
          })}
        </ul>
      )}
    </section>
  );
}
