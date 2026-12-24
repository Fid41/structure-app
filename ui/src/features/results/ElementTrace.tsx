import { useEffect } from "react";
import { Button } from "../../components/Button";
import { StatusBadge } from "../../components/StatusBadge";
import { ELEMENT_STATUSES, type ElementStatus } from "../../components/status";
import { stepText } from "../calc-panel/plainText";
import { StepList, useCopy } from "../calc-panel/StepList";
import type { CalcStep } from "../calc-panel/types";
import { useProjectStore } from "../project/projectStore";
import { useTraceStore } from "./traceStore";

const KIND_LABELS: Record<string, string> = {
  column: "Column",
  beam: "Beam",
  slab: "Slab",
  wall: "Wall",
  foundation: "Foundation",
};

function asStatus(value: string | undefined): ElementStatus {
  return ELEMENT_STATUSES.find((s) => s === value) ?? "not_designed";
}

/** The project element's stored analysis trace in the Calculations panel (spec 17 step 4):
 * engine calc steps grouped as the engine named them (a column's takedown by storey), the
 * element's status, and an out-of-date note when its inputs changed since the run. */
export function ElementTrace({ elementId }: { elementId: string }) {
  const opened = useProjectStore((s) => s.opened);
  const result = opened?.project.results.find((r) => r.element_id === elementId);
  const element = opened?.project.elements.find((e) => e.id === elementId);
  const key = [
    opened?.path ?? "",
    elementId,
    String(opened?.history.model_revision ?? ""),
    result?.input_hash ?? "",
  ].join("|");
  const load = useTraceStore((s) => s.load);
  const shown = useTraceStore((s) => (s.key === key ? s : null));
  const copy = useCopy();
  useEffect(() => load(elementId, key), [load, elementId, key]);

  if (!opened) return null;
  const storeyNames = Object.fromEntries(opened.project.storeys.map((s) => [s.id, s.name]));
  const trace = shown?.trace ?? null;
  const copyStep = (step: CalcStep) => copy(stepText(step), "step");
  const copyAll = () =>
    trace &&
    copy(
      [`${elementId} · ${opened.code_label}`, ...trace.steps.map(stepText)].join("\n\n"),
      "all steps",
    );

  return (
    <div className="flex flex-col gap-3 text-text">
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="font-mono text-sm font-semibold">{elementId}</h3>
        {element && (
          <span className="text-xs text-text-muted">
            {KIND_LABELS[element.kind] ?? element.kind}
          </span>
        )}
        <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
          {opened.code_label}
        </span>
        <StatusBadge status={asStatus(result?.status)} />
        {trace && (
          <Button variant="ghost" className="ml-auto" onClick={copyAll}>
            Copy all
          </Button>
        )}
      </header>
      {shown?.missing && (
        <p className="text-text-muted">No analysis yet: run Analyse to see how its loads arrive.</p>
      )}
      {shown?.error && (
        <p className="text-status-fail-text">Could not read the trace: {shown.error}</p>
      )}
      {trace?.out_of_date && (
        <p role="status">
          <span aria-hidden="true" className="text-status-warn-text">
            ⟳{" "}
          </span>
          Out of date: inputs changed since this analysis. Re-run to update.
        </p>
      )}
      {trace && <StepList steps={trace.steps} onCopy={copyStep} locationNames={storeyNames} />}
    </div>
  );
}
