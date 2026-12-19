import { useState } from "react";
import { Button } from "../../components/Button";
import { Input } from "../../components/Input";
import { Modal } from "../../components/Modal";
import { useToast } from "../../components/toastContext";
import { useErrorStore } from "../errors/errorStore";
import { savePdfFile } from "../files/bridge";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useBbsStore } from "./bbsStore";

type Shared = "project" | "made_by" | "checked_by" | "date" | "revision" | "company";

/** The calc sheet's header fields (kept for the session, shared with calc sheets). */
const SHARED: readonly (readonly [Shared, string])[] = [
  ["project", "Project / site"],
  ["revision", "Rev."],
  ["date", "Date"],
  ["made_by", "Prepared by"],
  ["checked_by", "Checked by"],
  ["company", "Company"],
];

export interface BbsExportModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  fileName: string;
}

/** BS 8666 header fields for the schedule PDF (spec 25 step 3b); the engine makes the PDF of
 * the shown filter, Electron saves it. Nothing here is stored in the project. */
export function BbsExportModal({ open, onOpenChange, fileName }: BbsExportModalProps) {
  const toast = useToast();
  const sheet = useQuickBeamStore((s) => s.sheet);
  const setSheet = useQuickBeamStore((s) => s.setSheet);
  const { refs, setRefs, pdf, schedule } = useBbsStore();
  const [exporting, setExporting] = useState(false);
  const report = useErrorStore((s) => s.report);

  async function exportPdf(): Promise<void> {
    setExporting(true);
    try {
      const saved = await savePdfFile(fileName, await pdf(sheet.header));
      if (saved.saved) toast({ tone: "info", message: `Saved to ${saved.path}` });
      onOpenChange(false);
    } catch (error: unknown) {
      onOpenChange(false); // the Messages panel shows the reason
      report(
        "Bar schedule",
        `PDF not exported: ${error instanceof Error ? error.message : String(error)}`,
      );
    } finally {
      setExporting(false);
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="Export bar bending schedule"
      description={schedule?.partial || "The whole building's schedule."}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" disabled={exporting} onClick={() => void exportPdf()}>
            {exporting ? "Exporting…" : "Export"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {schedule?.out_of_date && (
          <p role="status" className="border-l-4 border-status-fail pl-2 text-xs">
            Every page will say OUT OF DATE – NOT FOR CUTTING: re-run Design to issue it.
          </p>
        )}
        <div className="grid grid-cols-2 gap-2">
          <Input
            label="Schedule ref"
            value={refs.schedule_ref}
            maxLength={200}
            onChange={(e) => setRefs({ ...refs, schedule_ref: e.target.value })}
          />
          <Input
            label="Drawing ref"
            value={refs.drawing_ref}
            maxLength={200}
            onChange={(e) => setRefs({ ...refs, drawing_ref: e.target.value })}
          />
          {SHARED.map(([field, label]) => (
            <Input
              key={field}
              label={label}
              value={sheet.header[field]}
              maxLength={200}
              onChange={(e) =>
                setSheet({ ...sheet, header: { ...sheet.header, [field]: e.target.value } })
              }
            />
          ))}
        </div>
      </div>
    </Modal>
  );
}
