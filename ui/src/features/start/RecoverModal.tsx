import { useState } from "react";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import type { RecoveryInfo } from "../project/projectStore";

const TIME = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

/** Local date and time, as shown in the lists; the text as given if it is not a time. */
export function snapshotTime(iso: string): string {
  const when = new Date(iso);
  return Number.isNaN(when.getTime()) ? iso : TIME.format(when);
}

export function fileName(path: string): string {
  return path.split(/[\\/]/).at(-1) ?? path;
}

interface RecoverModalProps {
  target: { path: string; info: RecoveryInfo } | null;
  onClose: () => void;
  onRecover: (path: string, backup: string) => void;
}

/** Snapshots of one project, newest first; the newest is chosen by default. */
export function RecoverModal({ target, onClose, onRecover }: RecoverModalProps) {
  const [picked, setPicked] = useState<string | null>(null);
  const backups = target?.info.backups ?? [];
  const chosen = picked ?? backups[0]?.name ?? null;
  const name = target ? fileName(target.path) : "";

  return (
    <Modal
      open={target !== null}
      onOpenChange={(open) => {
        if (!open) {
          setPicked(null);
          onClose();
        }
      }}
      title={`Recover ${name}`}
      description="The chosen snapshot replaces the project file. The file as it is now is kept as a snapshot."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            disabled={chosen === null}
            onClick={() => {
              if (target && chosen) onRecover(target.path, chosen);
              setPicked(null);
            }}
          >
            Recover
          </Button>
        </>
      }
    >
      {backups.length === 0 ? (
        <p className="text-text-muted">No snapshots found for {name}.</p>
      ) : (
        <fieldset className="flex max-h-64 flex-col gap-1 overflow-y-auto">
          <legend className="sr-only">Snapshots, newest first</legend>
          {backups.map((backup, index) => (
            <label key={backup.name} className="flex items-center gap-2">
              <input
                type="radio"
                name="snapshot"
                className="accent-accent"
                checked={backup.name === chosen}
                onChange={() => setPicked(backup.name)}
              />
              <span className="font-mono tabular-nums">{snapshotTime(backup.saved_at)}</span>
              {index === 0 && <span className="text-xs text-text-muted">newest</span>}
            </label>
          ))}
        </fieldset>
      )}
    </Modal>
  );
}
