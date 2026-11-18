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
      description="You can undo this with Ctrl+Z."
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
