import { useState, type ReactNode } from "react";
import { useToast } from "../../components/toastContext";
import { CalcPanel } from "../calc-panel/CalcPanel";
import type { Suggestion } from "../calc-panel/types";
import { useLayoutStore } from "../shell/layoutStore";
import { ExportPdfModal } from "./ExportPdfModal";
import { useQuickBeamStore } from "./quickBeamStore";

const CODE_LABELS: Record<string, string> = { BS8110: "BS 8110" };

/** The quick beam's last result in the calc panel, or `empty` when there is none. */
export function QuickBeamCalc({ empty }: { empty: ReactNode }) {
  const toast = useToast();
  const result = useQuickBeamStore((s) => s.result);
  const changed = useQuickBeamStore((s) => s.changedSinceResult);
  const suggest = useQuickBeamStore((s) => s.suggest);
  const setMainView = useLayoutStore((s) => s.setMainView);
  const [exportOpen, setExportOpen] = useState(false);
  if (result === null) return <>{empty}</>;

  function onSuggestion(suggestion: Suggestion): void {
    if (suggest(suggestion)) {
      setMainView("quickBeam");
      toast({ tone: "info", message: `Filled in: ${suggestion.message}. Submit to re-run.` });
    } else {
      toast({ tone: "error", message: `No form field for this suggestion: ${suggestion.message}` });
    }
  }

  return (
    <div className="flex flex-col gap-3">
      {changed && (
        <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-xs text-text">
          ⟳ Out of date: inputs changed. Submit the form to re-run.
        </p>
      )}
      <CalcPanel
        elementId={result.element_id}
        codeLabel={`${CODE_LABELS[result.code] ?? result.code} · ${result.edition}`}
        result={result.design}
        sections={result.sections}
        analysis={result.analysis}
        onSuggestion={onSuggestion}
        onExportPdf={() => setExportOpen(true)}
      />
      <ExportPdfModal open={exportOpen} onOpenChange={setExportOpen} />
    </div>
  );
}
