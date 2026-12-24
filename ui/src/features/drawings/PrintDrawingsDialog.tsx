import { useState } from "react";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { Select } from "../../components/Select";
import { useToast } from "../../components/toastContext";
import { useErrorStore } from "../errors/errorStore";
import { saveDrawingFile, savePdfFile } from "../files/bridge";
import { useProjectStore } from "../project/projectStore";
import { printFileName, usePrintStore, type Paper } from "./printStore";

const KIND_NAMES: Record<string, string> = {
  beam: "Beams",
  slab: "Slab plans",
  column: "Columns",
  foundation: "Foundations",
};
const PAPERS: { value: Paper; label: string }[] = [
  { value: "A3", label: "A3 landscape" },
  { value: "A4", label: "A4 landscape" },
];

/** Print drawings to one PDF (spec 26 step 3, unit 6.5c-2): every drawing checked by the
 * engine on the chosen paper; the ones it cannot print are disabled with its reason. */
export function PrintDrawingsDialog() {
  const toast = useToast();
  const report = useErrorStore((s) => s.report);
  const project = useProjectStore((s) => s.opened?.project.settings.name ?? "");
  const { open, paper, heads, check, selected, error } = usePrintStore();
  const { close, setPaper, toggle, selectAll, pdf, zip } = usePrintStore();
  const [exporting, setExporting] = useState(false);
  const rows = new Map(check?.drawings.map((r) => [r.drawing_id, r]) ?? []);
  const clashing = check?.drawings.filter((r) => selected.includes(r.drawing_id) && r.clashes > 0);
  const sheets = check?.drawings
    .filter((r) => selected.includes(r.drawing_id))
    .reduce((sum, r) => sum + r.sheets, 0);

  async function exportFile(kind: "pdf" | "zip"): Promise<void> {
    setExporting(true);
    const titles = heads.filter((h) => selected.includes(h.id)).map((h) => h.title);
    try {
      // the ZIP is always named for the drawings: one DXF per drawing inside it
      const name = printFileName(project, kind === "pdf" ? titles : [], new Date(), kind);
      const saved =
        kind === "pdf"
          ? await savePdfFile(name, await pdf())
          : await saveDrawingFile("zip", name, await zip());
      if (saved.saved) toast({ tone: "info", message: `Saved to ${saved.path}` });
      close();
    } catch (failure: unknown) {
      close(); // the Messages panel shows the reason
      const text = failure instanceof Error ? failure.message : String(failure);
      report(
        "Drawings",
        `${kind === "pdf" ? "Drawings not printed" : "DXF not exported"}: ${text}`,
      );
    } finally {
      setExporting(false);
    }
  }

  const kinds = [...new Set(heads.map((h) => h.kind))];
  return (
    <Modal
      open={open}
      onOpenChange={(next) => (next ? undefined : close())}
      title="Print drawings"
      description="The chosen drawings as shown (scales, moves, notes, title block), in one PDF, or one DXF each (model space at 1:1) in a ZIP."
      footer={
        <>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button
            variant="secondary"
            disabled={exporting || selected.length === 0}
            onClick={() => void exportFile("zip")}
          >
            Export DXF (ZIP)…
          </Button>
          <Button
            variant="primary"
            disabled={exporting || selected.length === 0}
            onClick={() => void exportFile("pdf")}
          >
            {exporting ? "Printing…" : "Print to PDF"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="flex items-end gap-3">
          <Select
            label="Paper"
            value={paper}
            options={PAPERS}
            onChange={(e) => setPaper(e.target.value as Paper)}
          />
          <Button variant="secondary" onClick={() => selectAll(true)}>
            All
          </Button>
          <Button variant="secondary" onClick={() => selectAll(false)}>
            None
          </Button>
        </div>
        {error !== null && <p role="alert">{error}</p>}
        {error === null && heads.length === 0 && <p>No drawings yet: run Design first.</p>}
        {error === null && heads.length > 0 && check === null && <p role="status">Checking…</p>}
        {check !== null && (
          <div className="max-h-80 overflow-auto relative" aria-label="Drawings to print">
            {kinds.map((kind) => (
              <fieldset key={kind} className="mb-2">
                <legend className="text-xs font-medium text-text-secondary">
                  {KIND_NAMES[kind] ?? kind}
                </legend>
                {heads
                  .filter((h) => h.kind === kind)
                  .map((h) => {
                    const row = rows.get(h.id);
                    const ok = row?.printable ?? false;
                    return (
                      <label key={h.id} className="flex items-start gap-2 py-0.5">
                        <input
                          type="checkbox"
                          aria-label={h.title}
                          checked={selected.includes(h.id)}
                          disabled={!ok}
                          onChange={() => toggle(h.id)}
                          aria-describedby={ok ? undefined : `print-reason-${h.id}`}
                        />
                        <span className="min-w-0">
                          <span className={ok ? "" : "text-text-secondary"}>{h.title}</span>
                          {h.out_of_date && (
                            <span className="ml-2 text-status-warn-text">⟳ Out of date</span>
                          )}
                          {ok && row && (
                            <span className="ml-2 text-text-secondary">
                              {row.sheets === 1 ? "1 sheet" : `${row.sheets} sheets`}
                            </span>
                          )}
                          {!ok && row?.reason && (
                            <span
                              id={`print-reason-${h.id}`}
                              className="block text-xs text-status-fail-text"
                            >
                              ✗ {row.reason}
                            </span>
                          )}
                        </span>
                      </label>
                    );
                  })}
              </fieldset>
            ))}
          </div>
        )}
        {clashing !== undefined && clashing.length > 0 && (
          <div role="status" className="border-l-4 border-status-warn pl-2 text-xs">
            {clashing.map((r) => (
              <p key={r.drawing_id}>
                ⚠ {r.title}: {r.clashes === 1 ? "1 label clashes" : `${r.clashes} labels clash`}{" "}
                (shown red on screen, not on paper)
              </p>
            ))}
          </div>
        )}
        {check !== null && (
          <p className="text-xs text-text-secondary">
            {selected.length} drawing{selected.length === 1 ? "" : "s"} · {sheets ?? 0} sheet
            {sheets === 1 ? "" : "s"} on {paper}
          </p>
        )}
      </div>
    </Modal>
  );
}
