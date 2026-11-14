import { useState } from "react";
import { enginePostPdf } from "../../api/client";
import { Button } from "../../components/Button";
import { Input } from "../../components/Input";
import { Modal } from "../../components/Modal";
import { Select } from "../../components/Select";
import { useToast } from "../../components/toastContext";
import { useErrorStore } from "../errors/errorStore";
import { savePdfFile } from "../files/bridge";
import { useQuickBeamStore, type SheetDetail, type SheetSettings } from "./quickBeamStore";

type HeaderField = keyof SheetSettings["header"];

const FIELDS: readonly (readonly [HeaderField, string])[] = [
  ["job_number", "Job No."],
  ["project", "Project"],
  ["made_by", "Made by"],
  ["checked_by", "Checked by"],
  ["date", "Date"],
  ["revision", "Rev."],
  ["company", "Company"],
];

const DETAIL_OPTIONS = [
  { value: "standard", label: "Standard (governing sections and failures)" },
  { value: "full", label: "Full (every step)" },
];

function toDetail(value: string): SheetDetail {
  return value === "full" ? "full" : "standard";
}

/** Today as YYYY-MM-DD in local time (header text only). */
function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export interface ExportPdfModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** Header fields and detail level for the calc sheet, then: engine makes the PDF from the
 * request of the shown result (the design is re-run there), Electron saves it. */
export function ExportPdfModal({ open, onOpenChange }: ExportPdfModalProps) {
  const toast = useToast();
  const stored = useQuickBeamStore((s) => s.sheet);
  const setSheet = useQuickBeamStore((s) => s.setSheet);
  const request = useQuickBeamStore((s) => s.resultRequest);
  const outOfDate = useQuickBeamStore((s) => s.changedSinceResult);
  const [exporting, setExporting] = useState(false);
  const reportError = useErrorStore((s) => s.report);
  const clearErrors = useErrorStore((s) => s.clearSource);
  const sheet: SheetSettings = {
    ...stored,
    header: { ...stored.header, date: stored.header.date || today() },
  };

  function setField(field: HeaderField, value: string): void {
    setSheet({ ...sheet, header: { ...sheet.header, [field]: value } });
  }

  async function exportPdf(): Promise<void> {
    if (request === null) return;
    setSheet(sheet);
    setExporting(true);
    try {
      const bytes = await enginePostPdf("/api/v1/reports/calc-sheet", {
        beam: request,
        header: sheet.header,
        detail: sheet.detail,
      });
      const saved = await savePdfFile(`${request.element_id}-calc-sheet.pdf`, bytes);
      clearErrors("Export PDF");
      if (saved.saved) toast({ tone: "info", message: `Saved to ${saved.path}` });
      onOpenChange(false);
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : String(error);
      // Close the (modal) dialog so the Errors panel, which shows the message, is visible.
      // The header fields stay in the store for the next try.
      onOpenChange(false);
      reportError("Export PDF", `PDF not exported: ${message}`);
    } finally {
      setExporting(false);
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="Export calc sheet"
      description="The engine re-runs the design of the shown result and prints it."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={request === null || exporting}
            onClick={() => void exportPdf()}
          >
            {exporting ? "Exporting…" : "Export"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {outOfDate && (
          <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-xs">
            ⟳ Inputs changed since the last run: the PDF is of the shown result. Submit the form
            first to include your changes.
          </p>
        )}
        <div className="grid grid-cols-2 gap-2">
          {FIELDS.map(([field, label]) => (
            <Input
              key={field}
              label={label}
              value={sheet.header[field]}
              maxLength={200}
              onChange={(event) => setField(field, event.target.value)}
            />
          ))}
        </div>
        <Select
          label="Detail"
          options={DETAIL_OPTIONS}
          value={sheet.detail}
          onChange={(event) => setSheet({ ...sheet, detail: toDetail(event.target.value) })}
        />
      </div>
    </Modal>
  );
}
