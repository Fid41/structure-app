import { useEffect, useState } from "react";
import { enginePostPdfAt } from "../../api/client";
import { Select } from "../../components/Select";
import { CalcPanel } from "../calc-panel/CalcPanel";
import type { DesignResult, Suggestion } from "../calc-panel/types";
import { useEditorStore } from "../editor/editorStore";
import { useProjectStore } from "../project/projectStore";
import { CalcSheetModal } from "../quick-beam/ExportPdfModal";
import { type ColumnDesign, useColumnDesignStore } from "./columnDesignStore";
import { useApplySuggestion } from "./designActions";

const cell = "px-1.5 py-0.5 align-top";
const value = `${cell} whitespace-nowrap font-mono tabular-nums`;

/** Every storey of the column: its governing case, actions, bars, links and status. */
function ColumnStoreys({ design, shown }: { design: ColumnDesign; shown: string }) {
  return (
    <div className="overflow-x-auto">
      <table aria-label="Column storeys" className="w-full border-collapse text-xs">
        <tbody>
          {[...design.storeys].reverse().map((s) => (
            <tr
              key={s.storey_id}
              aria-current={s.storey_id === shown ? "true" : undefined}
              className={`border-b border-border ${s.storey_id === shown ? "bg-selection" : ""}`}
            >
              <th scope="row" className={`${cell} text-left font-normal`}>
                {s.storey_name}
              </th>
              <td className={value}>{s.n_text}</td>
              <td className={value}>
                {s.mx_text} · {s.my_text}
              </td>
              <td className={value}>{s.bars}</td>
              <td className={value}>{s.links}</td>
              <td
                className={`${cell} whitespace-nowrap ${s.status === "fail" ? "text-status-fail-text" : ""}`}
              >
                {s.status === "fail" ? "✗ Fails" : "✓ OK"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const FIXES_TEXT: Partial<Record<ColumnDesign["fixes_state"], string>> = {
  working: "Working out suggestions…",
  out_of_date: "Re-run to get suggestions.",
};

/** The steps of one storey (step ids `column.C1.<part>.<storey>.…`); the suggestions the
 * engine worked out on demand take the place of the stored ones (the Design job stores none). */
function storeyResult(design: ColumnDesign, storey: string): DesignResult {
  const steps = design.design.steps.filter((s) => s.id.split(".")[3] === storey);
  const suggestions: Suggestion[] = design.suggestions.map((s) => ({
    message: s.message,
    field: s.field,
    proposed_value: s.proposed_value,
    check_ids: s.check_ids,
  }));
  return { ...design.design, steps, suggestions };
}

/** A designed column in the Calculations panel (spec 20 step 2d): a storey selector (the
 * current storey by default), the storeys table, then that storey's steps in the shared calc
 * panel. Suggestions are worked out by the engine when asked: "Working out suggestions…"
 * while it works, "Re-run to get suggestions" when the design is out of date. */
export function ColumnDesignPanel({ elementId }: { elementId: string }) {
  const opened = useProjectStore((s) => s.opened);
  const current = useEditorStore((s) => s.currentStoreyId);
  const result = opened?.project.results.find((r) => r.element_id === elementId);
  const key = [
    opened?.path ?? "",
    elementId,
    String(opened?.history.model_revision ?? ""),
    result?.input_hash ?? "",
    result?.status ?? "",
  ].join("|");
  const load = useColumnDesignStore((s) => s.load);
  const shown = useColumnDesignStore((s) => (s.key === key ? s : null));
  const applyAction = useApplySuggestion(shown?.design?.suggestions ?? []);
  const [chosen, setChosen] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  useEffect(() => load(elementId, key), [load, elementId, key]);

  const design = shown?.design ?? null;
  if (shown?.error)
    return <p className="text-status-fail-text">Could not read the design: {shown.error}</p>;
  if (!design) return <p className="text-text-muted">Reading the design…</p>;

  const ids = design.storeys.map((s) => s.storey_id);
  const storey =
    [chosen, current].find((s): s is string => s !== null && ids.includes(s)) ?? ids[0] ?? "";
  const shownResult = storeyResult(design, storey);
  const apply = (suggestion: Suggestion) =>
    applyAction(suggestion, shownResult.suggestions.indexOf(suggestion));
  const note =
    design.fixes_state === "failed"
      ? `Couldn't work out suggestions: ${design.fixes_error ?? "unknown error"}`
      : FIXES_TEXT[design.fixes_state];

  return (
    <div className="flex flex-col gap-3">
      {design.out_of_date && (
        <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-sm">
          <span aria-hidden="true" className="text-status-warn-text">
            ⟳{" "}
          </span>
          Out of date: inputs changed since this design. Re-run to update.
        </p>
      )}
      <p className="text-sm">
        <span className="text-text-muted">Size b×h </span>
        <span className="font-mono">{design.size_text} mm</span>
      </p>
      <Select
        label="Storey"
        value={storey}
        options={[...design.storeys].reverse().map((s) => ({
          value: s.storey_id,
          label: `${s.storey_name}${s.status === "fail" ? " ✗" : ""}`,
        }))}
        onChange={(event) => setChosen(event.target.value)}
      />
      <ColumnStoreys design={design} shown={storey} />
      {note && (
        <p role="status" className="text-sm text-text-muted">
          {note}
        </p>
      )}
      <CalcPanel
        elementId={elementId}
        codeLabel={design.code_label}
        result={shownResult}
        onSuggestion={apply}
        onExportPdf={() => setExporting(true)}
      />
      <CalcSheetModal
        open={exporting}
        onOpenChange={setExporting}
        description="The stored design of this column, every storey, as shown."
        warning={
          design.out_of_date
            ? "Inputs changed since this design: every page will say OUT OF DATE. Re-run first to issue it."
            : null
        }
        fileName={`${elementId}-calc-sheet.pdf`}
        makePdf={(sheet) =>
          enginePostPdfAt(
            "/api/v1/results/{element_id}/calc-sheet",
            { element_id: elementId },
            { header: sheet.header, detail: sheet.detail },
          )
        }
      />
    </div>
  );
}
