// The right dock's Drawing tab (founder): the open drawing's view scales, picked label and bar
// change, notes, title block, bar key and warnings, so the sheet keeps the whole centre area.
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useResultsKey } from "../results/tableParts";
import { exportDrawingDxf } from "./drawingFiles";
import { DrawingEditsPanel } from "./DrawingEditsPanel";
import { useDrawingsStore } from "./drawingsStore";

export function DrawingDockPanel() {
  const resultsKey = useResultsKey();
  const drawing = useDrawingsStore((s) => s.drawing);
  const refused = useDrawingsStore((s) => s.refused);
  const label = useDrawingsStore((s) => s.label);
  const toast = useToast();
  if (drawing === null || refused !== null) {
    return <p className="text-text-muted">Open a drawing to edit it.</p>;
  }
  return (
    <div className="flex flex-col gap-4">
      <Button
        variant="secondary"
        onClick={() =>
          void exportDrawingDxf(drawing.id, drawing.title).then(
            (message) => message !== null && toast({ tone: "info", message }),
          )
        }
      >
        Export DXF…
      </Button>
      <DrawingEditsPanel drawing={drawing} picked={label} version={resultsKey} />
      {drawing.bar_key.length > 0 && (
        <section aria-label="Bar key" className="text-xs">
          <h3 className="text-text-muted">Bar key</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 font-mono">
            {drawing.bar_key.map((k) => (
              <div key={k.label} className="contents">
                <dt>{k.label}</dt>
                <dd>{k.full}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {drawing.warnings.length > 0 && (
        <section aria-label="Drawing warnings" className="flex flex-col gap-1 text-xs">
          {drawing.warnings.map((w) => (
            <p key={w}>
              <span aria-hidden="true">⚠ </span>
              {w}
            </p>
          ))}
        </section>
      )}
    </div>
  );
}
