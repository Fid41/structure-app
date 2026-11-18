// Confirmation before deleting elements (spec 10 step 2c-2; ui-context §5). It lists what
// the engine's dry run found: the selected elements, their dependents (slabs bounded by a
// deleted beam or wall, foundations under a deleted column or wall) and the loads on them.
// Cancel sends nothing; Delete sends one undoable command.
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";

const KIND_NAME: Record<string, string> = {
  column: "column",
  beam: "beam",
  slab: "slab",
  wall: "wall",
  foundation: "foundation",
};

export function DeleteElementsDialog() {
  const pending = useEditorStore((s) => s.pendingDelete);
  const setPending = useEditorStore((s) => s.setPendingDelete);
  const elements = useProjectStore((s) => s.opened?.project.elements);
  const command = useGridsStoreysStore((s) => s.command);
  const kindOf = (id: string) => {
    const element = elements?.find((e) => e.id === id);
    if (element === undefined) return id;
    // "S5 (cantilever slab)": the cantilever is named, as everywhere (spec 10 step 3c).
    const kind = element.kind === "slab" && element.cantilever ? "cantilever slab" : null;
    return `${id} (${kind ?? KIND_NAME[element.kind] ?? element.kind})`;
  };
  const what = pending?.elements.join(", ") ?? "";
  const confirm = async () => {
    if (pending === null) return;
    setPending(null);
    const ok = await command({ type: "delete_elements", ids: pending.elements, dry_run: false });
    if (ok) useSelectionStore.getState().clear();
  };

  return (
    <Modal
      open={pending !== null}
      onOpenChange={(open) => !open && setPending(null)}
      title={`Delete ${what}?`}
      description="You can undo this with Ctrl+Z."
      footer={
        <>
          <Button onClick={() => setPending(null)}>Cancel</Button>
          <Button variant="danger" onClick={() => void confirm()}>
            Delete
          </Button>
        </>
      }
    >
      {pending !== null && (
        <div className="flex flex-col gap-2 text-sm">
          <p>Deleted: {pending.elements.map(kindOf).join(", ")}</p>
          {pending.dependents.length > 0 && (
            <p>Also deleted with them: {pending.dependents.map(kindOf).join(", ")}</p>
          )}
          {pending.loads.length > 0 && <p>Loads removed: {pending.loads.join(", ")}</p>}
          {pending.warnings.map((warning) => (
            <p key={warning} className="font-medium">
              Warning: {warning} (kept; fix it before analysis).
            </p>
          ))}
        </div>
      )}
    </Modal>
  );
}
