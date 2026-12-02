import { useEffect, useState } from "react";
import { enginePostPdfAt } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useToast } from "../../components/toastContext";
import { CalcPanel } from "../calc-panel/CalcPanel";
import type { Suggestion } from "../calc-panel/types";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { CalcSheetModal } from "../quick-beam/ExportPdfModal";
import { openField } from "../ribbon/ribbonTabs";
import { useBeamDesignStore } from "./beamDesignStore";

type JsonValue = components["schemas"]["JsonValue"];

/** The settings field a grade suggestion opens, by its project setup label. */
const SETTING_LABELS: Record<string, string> = {
  "bs8110.fcu_MPa": "Concrete fcu",
  "ec2.fck_MPa": "Concrete fck",
};

interface SetProperty {
  kind: "set_property";
  element_ids: string[];
  field: string;
  value: JsonValue;
}
interface OpenSetting {
  kind: "settings";
  field: string;
}

function asAction(value: unknown): SetProperty | OpenSetting | null {
  if (typeof value !== "object" || value === null || !("kind" in value)) return null;
  if (value.kind === "set_property" || value.kind === "settings") {
    return value as SetProperty | OpenSetting;
  }
  return null;
}

/** A designed beam in the Calculations panel (spec 18 step 2b-1): its stored design in the
 * shared calc panel, failures and warnings first. A suggestion button applies the engine's
 * edit as one undoable command (a grade opens project setup at that field); Export PDF prints
 * the stored result, with the engine's OUT OF DATE banner when stale. */
export function BeamDesignPanel({ elementId }: { elementId: string }) {
  const opened = useProjectStore((s) => s.opened);
  const result = opened?.project.results.find((r) => r.element_id === elementId);
  const key = [
    opened?.path ?? "",
    elementId,
    String(opened?.history.model_revision ?? ""),
    result?.input_hash ?? "",
    result?.status ?? "",
  ].join("|");
  const load = useBeamDesignStore((s) => s.load);
  const shown = useBeamDesignStore((s) => (s.key === key ? s : null));
  const command = useGridsStoreysStore((s) => s.command);
  const toast = useToast();
  const [exporting, setExporting] = useState(false);
  useEffect(() => load(elementId, key), [load, elementId, key]);

  const design = shown?.design ?? null;
  if (shown?.error)
    return <p className="text-status-fail">Could not read the design: {shown.error}</p>;
  if (!design) return <p className="text-text-muted">Reading the design…</p>;

  const apply = (suggestion: Suggestion) => {
    const index = design.design.suggestions.indexOf(suggestion);
    const action = asAction(design.suggestions[index]?.action);
    if (action?.kind === "settings") {
      openField("projectSetup", SETTING_LABELS[action.field] ?? action.field);
      return;
    }
    if (action?.kind !== "set_property") return;
    const { element_ids: ids, field, value } = action;
    void command({ type: "set_property", ids, field, value }).then((ok) => {
      if (ok) toast({ tone: "info", message: `Applied: ${suggestion.message} (Ctrl+Z undoes)` });
    });
  };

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
      <CalcPanel
        elementId={elementId}
        codeLabel={design.code_label}
        result={design.design}
        sections={design.sections}
        analysis={design.analysis}
        warnings={design.warnings}
        onSuggestion={apply}
        onExportPdf={() => setExporting(true)}
      />
      <CalcSheetModal
        open={exporting}
        onOpenChange={setExporting}
        description="The stored design of this beam, as shown."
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
