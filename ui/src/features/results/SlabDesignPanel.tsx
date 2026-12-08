import { useEffect, useState } from "react";
import { enginePostPdfAt } from "../../api/client";
import { CalcPanel } from "../calc-panel/CalcPanel";
import type { Suggestion } from "../calc-panel/types";
import { useProjectStore } from "../project/projectStore";
import { CalcSheetModal } from "../quick-beam/ExportPdfModal";
import { type SlabDesign, useSlabDesignStore } from "./beamDesignStore";
import { useApplySuggestion } from "./designActions";

const cell = "px-1.5 py-0.5 align-top";
const STATUS = { pass: "✓ OK", fail: "✗ Fails" } as const;

/** The slab's sections as the engine names them, per metre width; the back-span uplift
 * check is a row of its own with its own status (founder). */
function SlabSections({ design }: { design: SlabDesign }) {
  return (
    <table aria-label="Slab sections" className="w-full border-collapse text-xs">
      <tbody>
        {design.sections.map((s) => (
          <tr key={s.location} className="border-b border-border">
            <th scope="row" className={`${cell} text-left font-normal`}>
              {s.label}
            </th>
            <td className={`${cell} font-mono tabular-nums`}>
              {s.kind === "uplift" ? s.reaction_text : s.moment_text}
            </td>
            <td className={`${cell} font-mono tabular-nums`}>{s.as_req_text}</td>
            <td className={`${cell} font-mono tabular-nums`}>{s.bars}</td>
            <td className={`${cell} ${s.status === "fail" ? "text-status-fail" : ""}`}>
              {STATUS[s.status === "fail" ? "fail" : "pass"]}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A designed slab in the Calculations panel (spec 19 step 3b-2): method, panel case or end
 * conditions, its sections, then the stored design in the shared calc panel (failures and
 * warnings first). Suggestion buttons apply the engine's edit (one undoable command) or open
 * the setting they change; Export PDF prints the stored result (OUT OF DATE when stale). */
export function SlabDesignPanel({ elementId }: { elementId: string }) {
  const opened = useProjectStore((s) => s.opened);
  const result = opened?.project.results.find((r) => r.element_id === elementId);
  const key = [
    opened?.path ?? "",
    elementId,
    String(opened?.history.model_revision ?? ""),
    result?.input_hash ?? "",
    result?.status ?? "",
  ].join("|");
  const load = useSlabDesignStore((s) => s.load);
  const shown = useSlabDesignStore((s) => (s.key === key ? s : null));
  const applyAction = useApplySuggestion(shown?.design?.suggestions ?? []);
  const [exporting, setExporting] = useState(false);
  useEffect(() => load(elementId, key), [load, elementId, key]);

  const design = shown?.design ?? null;
  if (shown?.error)
    return <p className="text-status-fail">Could not read the design: {shown.error}</p>;
  if (!design) return <p className="text-text-muted">Reading the design…</p>;

  const apply = (suggestion: Suggestion) =>
    applyAction(suggestion, design.design.suggestions.indexOf(suggestion));

  return (
    <div className="flex flex-col gap-3">
      {design.out_of_date && (
        <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-sm">
          <span aria-hidden="true" className="text-status-out-of-date">
            ⟳{" "}
          </span>
          Out of date: inputs changed since this design. Re-run to update.
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-2 text-sm">
        <dt className="text-text-muted">Method</dt>
        <dd>{design.method}</dd>
        <dt className="text-text-muted">Panel case / edges</dt>
        <dd>{design.edges_text}</dd>
      </dl>
      <SlabSections design={design} />
      <CalcPanel
        elementId={elementId}
        codeLabel={design.code_label}
        result={design.design}
        warnings={design.warnings}
        onSuggestion={apply}
        onExportPdf={() => setExporting(true)}
      />
      <CalcSheetModal
        open={exporting}
        onOpenChange={setExporting}
        description="The stored design of this slab, as shown."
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
