// The model check list (spec 12 step 2), in the bottom drawer: the engine's issues grouped
// into Errors and Warnings, each with glyph and word (never colour alone), the engine's
// message and suggested fix, the elements and the storey. A click (or Enter) shows the
// issue on the plan; rows naming a selected element are highlighted (one selection store).
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useGridsStoreysStore, type Command } from "../grids-storeys/gridsStoreysStore";
import { useSelectionStore } from "../selection/selectionStore";
import { SEVERITY_GLYPH, SEVERITY_WORD, issueElementIds, type Severity } from "./issueView";
import { showIssue } from "./showIssue";
import { useReportStale, useValidationStore, type Issue } from "./validationStore";

const GROUPS: { severity: Severity; title: string; tone: string }[] = [
  { severity: "error", title: "Errors", tone: "text-status-fail-text border-status-fail" },
  {
    severity: "warning",
    title: "Warnings",
    tone: "text-status-warn-text border-status-out-of-date",
  },
];

const NO_STOREYS: readonly { id: string; name: string }[] = [];

export function ModelCheckPanel() {
  const report = useValidationStore((s) => s.report);
  const running = useValidationStore((s) => s.running);
  const validate = useValidationStore((s) => s.validate);
  const stale = useReportStale();
  const selected = useSelectionStore((s) => s.selectedIds);
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? NO_STOREYS);
  const storeyName = (id: string | null) =>
    id === null ? "Whole building" : (storeys.find((s) => s.id === id)?.name ?? id);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" disabled={running} onClick={() => void validate()}>
          {running ? "Validating…" : "Validate"}
        </Button>
        {report !== null && (
          <span className="text-text-muted">
            {report.summary_text}
            {stale && <span className="ml-2 text-status-warn-text">⟳ out of date</span>}
          </span>
        )}
      </div>
      {report === null ? (
        <p className="text-text-muted">Not checked yet: press Validate.</p>
      ) : report.issues.length === 0 ? (
        <p className="text-text-muted">✓ No problems found.</p>
      ) : (
        GROUPS.map(({ severity, title, tone }) => {
          const issues = report.issues.filter((i) => i.severity === severity);
          if (issues.length === 0) return null;
          return (
            <section key={severity} aria-label={`${title} (${String(issues.length)})`}>
              <h4 className="text-xs font-semibold text-text-muted">
                {title} ({issues.length})
              </h4>
              <ul className="flex flex-col gap-1">
                {issues.map((issue, i) => (
                  <IssueRow
                    key={`${issue.rule_id}-${String(i)}`}
                    issue={issue}
                    tone={tone}
                    selected={issue.select_keys.some((k) => selected.includes(k))}
                    storey={storeyName(issue.storey_id)}
                  />
                ))}
              </ul>
            </section>
          );
        })
      )}
    </div>
  );
}

function IssueRow(props: { issue: Issue; tone: string; selected: boolean; storey: string }) {
  const { issue, tone, selected, storey } = props;
  const ids = issueElementIds(issue);
  return (
    <li>
      <button
        type="button"
        aria-pressed={selected}
        onClick={() => showIssue(issue)}
        className={`flex w-full items-start gap-2 rounded border-l-4 py-1 pl-2 text-left ${tone} ${
          selected ? "bg-selection" : "hover:bg-bg"
        } focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent`}
      >
        <span aria-hidden="true">{SEVERITY_GLYPH[issue.severity]}</span>
        <span className="min-w-0 flex-1 text-text">
          <span className="sr-only">{SEVERITY_WORD[issue.severity]}: </span>
          <span className="block break-words">{issue.message}</span>
          <span className="block text-xs text-text-muted">{issue.fix}</span>
          <span className="block font-mono text-xs text-text-muted">
            {[...(ids.length > 0 ? [ids.join(", ")] : []), storey].join(" · ")}
          </span>
        </span>
      </button>
      {issue.action && <IssueActionButton action={issue.action} />}
    </li>
  );
}

/** The engine's fix for a foundation warning (spec 22 step 2d): one undoable command, or the
 * engine's reason it cannot be applied now. */
function IssueActionButton({ action }: { action: NonNullable<Issue["action"]> }) {
  const command = useGridsStoreysStore((s) => s.command);
  const toast = useToast();
  const apply = () =>
    void command(action.command as unknown as Command).then((ok) => {
      if (ok) toast({ tone: "info", message: `Applied: ${action.label} (Ctrl+Z undoes)` });
    });
  return (
    <div className="flex flex-wrap items-center gap-2 py-1 pl-6">
      <Button variant="secondary" disabled={action.disabled_reason !== null} onClick={apply}>
        {action.label}
      </Button>
      {action.disabled_reason && (
        <span className="text-xs text-text-muted">Not available: {action.disabled_reason}</span>
      )}
    </div>
  );
}
