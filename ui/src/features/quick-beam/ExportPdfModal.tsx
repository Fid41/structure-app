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

export interface CalcSheetModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  description: string;
  /** Shown above the fields (e.g. why the PDF may not match), or null. */
  warning: string | null;
  fileName: string;
  /** The engine's PDF bytes for these header fields and detail level; null: nothing to export. */
  makePdf: ((sheet: SheetSettings) => Promise<Uint8Array>) | null;
}

/** Header fields and detail level for a calc sheet; the engine makes the PDF, Electron saves
 * it (quick beam and building beams, spec 06 / 18). Header fields are kept for the session. */
export function CalcSheetModal({
  open,
  onOpenChange,
  description,
  warning,
  fileName,
  makePdf,
}: CalcSheetModalProps) {
  const toast = useToast();
  const stored = useQuickBeamStore((s) => s.sheet);
  const setSheet = useQuickBeamStore((s) => s.setSheet);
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
    if (makePdf === null) return;
    setSheet(sheet);
    setExporting(true);
    try {
      const saved = await savePdfFile(fileName, await makePdf(sheet));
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
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={makePdf === null || exporting}
            onClick={() => void exportPdf()}
          >
            {exporting ? "Exporting…" : "Export"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {warning && (
          <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-xs">
            ⟳ {warning}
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

export interface ExportPdfModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** The quick beam's calc sheet: the engine re-runs the design of the shown result's request. */
export function ExportPdfModal({ open, onOpenChange }: ExportPdfModalProps) {
  const request = useQuickBeamStore((s) => s.resultRequest);
  const outOfDate = useQuickBeamStore((s) => s.changedSinceResult);
  return (
    <CalcSheetModal
      open={open}
      onOpenChange={onOpenChange}
      description="The engine re-runs the design of the shown result and prints it."
      warning={
        outOfDate
          ? "Inputs changed since the last run: the PDF is of the shown result. Submit the form first to include your changes."
          : null
      }
      fileName={`${request?.element_id ?? "beam"}-calc-sheet.pdf`}
      makePdf={
        request === null
          ? null
          : (sheet) =>
              enginePostPdf("/api/v1/reports/calc-sheet", {
                beam: request,
                header: sheet.header,
                detail: sheet.detail,
              })
      }
    />
  );
}
