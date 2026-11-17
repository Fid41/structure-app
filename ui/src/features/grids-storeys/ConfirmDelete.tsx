// Confirmation before a destructive edit (ui-context.md §5). Cancel sends nothing.
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";

interface ConfirmDeleteProps {
  /** What is deleted, e.g. "storey Level 1"; null keeps the dialog closed. */
  what: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDelete({ what, onConfirm, onCancel }: ConfirmDeleteProps) {
  return (
    <Modal
      open={what !== null}
      onOpenChange={(open) => !open && onCancel()}
      title={`Delete ${what ?? ""}?`}
      description="This cannot be undone yet (undo arrives with spec 10)."
      footer={
        <>
          <Button onClick={onCancel}>Cancel</Button>
          <Button variant="danger" onClick={onConfirm}>
            Delete
          </Button>
        </>
      }
    />
  );
}
