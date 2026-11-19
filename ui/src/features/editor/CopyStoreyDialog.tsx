// Copy storey (spec 10 step 5): copy the source storey's columns, walls, beams and slabs to
// the chosen storeys in one undoable command. Every change of the choice sends the engine's
// dry run; the dialog prints its summary and skips as given ("12 copied, 3 skipped: already
// there"). Copy sends the same request for real. Foundations are never copied (engine).
import { useEffect, useRef, useState } from "react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Modal } from "../../components/Modal";
import { Select } from "../../components/Select";
import { useToast } from "../../components/toastContext";
import { useGridsStoreysStore, type CopyReport } from "../grids-storeys/gridsStoreysStore";
import { shownStoreyId, useEditorStore } from "./editorStore";

export function CopyStoreyDialog() {
  const open = useEditorStore((s) => s.copyStoreyOpen);
  const setOpen = useEditorStore((s) => s.setCopyStoreyOpen);
  if (!open) return null;
  return <CopyStoreyForm onClose={() => setOpen(false)} />;
}

function CopyStoreyForm({ onClose }: { onClose: () => void }) {
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? []);
  const copyStorey = useGridsStoreysStore((s) => s.copyStorey);
  const toast = useToast();
  const [source, setSource] = useState(
    () => shownStoreyId(useEditorStore.getState().currentStoreyId, storeys) ?? "",
  );
  const [targets, setTargets] = useState<string[]>([]);
  // The latest preview and the choice it is for; shown only while that choice stands.
  const [preview, setPreview] = useState<{ key: string; report: CopyReport | null } | null>(null);
  const request = useRef(0);
  const order = storeys.map((s) => s.id);
  // In storey order (lowest first), as the engine reports them.
  const chosen = order.filter((id) => targets.includes(id) && id !== source);
  const names = new Map(storeys.map((s) => [s.id, s.name]));
  const chosenKey = chosen.join(",");
  const key = `${source}|${chosenKey}`;
  const report = preview !== null && preview.key === key ? preview.report : null;

  useEffect(() => {
    const ticket = ++request.current;
    if (source === "" || chosenKey === "") return;
    void copyStorey(source, chosenKey.split(","), true).then((found) => {
      // only the latest choice
      if (ticket === request.current) setPreview({ key: `${source}|${chosenKey}`, report: found });
    });
  }, [source, chosenKey, copyStorey]);

  const above = order.slice(order.indexOf(source) + 1);
  const copy = async () => {
    const done = await copyStorey(source, chosen, false);
    if (done === null) return; // the engine's reason is in the Errors panel
    toast({ tone: "info", message: `Copy storey: ${done.summary_text}` });
    onClose();
  };

  return (
    <Modal
      open
      onOpenChange={(next) => !next && onClose()}
      title="Copy storey"
      description="Columns, walls, beams and slabs; never foundations. Elements already in place are skipped. You can undo this with Ctrl+Z."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            disabled={report === null || report.copied.length === 0}
            onClick={() => void copy()}
          >
            Copy
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <Select
          label="Copy from"
          value={source}
          options={[...storeys].reverse().map((s) => ({ value: s.id, label: s.name }))}
          onChange={(event) => {
            setSource(event.target.value);
            setTargets((list) => list.filter((id) => id !== event.target.value));
          }}
        />
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-xs text-text-muted">Copy to</legend>
          {[...storeys]
            .reverse()
            .filter((s) => s.id !== source)
            .map((s) => (
              <Checkbox
                key={s.id}
                label={s.name}
                checked={targets.includes(s.id)}
                onChange={(event) =>
                  setTargets((list) =>
                    event.target.checked ? [...list, s.id] : list.filter((id) => id !== s.id),
                  )
                }
              />
            ))}
          <div>
            <Button disabled={above.length === 0} onClick={() => setTargets(above)}>
              All storeys above
            </Button>
          </div>
        </fieldset>
        {report !== null && (
          <section aria-label="Copy preview" aria-live="polite" className="flex flex-col gap-1">
            <p className="font-medium">{report.summary_text}</p>
            {report.skipped.length > 0 && (
              <ul className="list-disc pl-5 text-text-muted">
                {report.skipped.map((s) => (
                  <li key={`${s.source_id}-${s.storey_id}`}>
                    {s.source_id} on {names.get(s.storey_id) ?? s.storey_id}: {s.detail}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </Modal>
  );
}
