// The engineer's edits in the right dock's Drawing tab (spec 26 step 2, unit 6.4b-2): the picked label
// or dimension (its full label, Reset position when moved), the notes (generated ones
// read-only, the engineer's editable) and the title block (this drawing's fields, the
// project's block). Every change is one engine command (undoable); fields commit on Enter or
// when they lose focus. A dimension's value is never editable.
import { useState } from "react";
import { Button } from "../../components/Button";
import { Input } from "../../components/Input";
import { Select } from "../../components/Select";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { CommitText } from "../project/CommitFields";
import { BarChange } from "./BarChange";
import type { Drawing } from "./drawingsStore";

type Command = Parameters<ReturnType<typeof useGridsStoreysStore.getState>["command"]>[0];

const DRAWING_FIELDS = [
  ["title", "Title"],
  ["number", "Drawing no."],
  ["revision", "Revision"],
  ["date", "Date"],
] as const;
/** Printed in the title block; an out-of-date drawing is never printed FOR CONSTRUCTION. */
const STATUSES = ["PRELIMINARY", "FOR APPROVAL", "FOR CONSTRUCTION"] as const;
const PROJECT_FIELDS = [
  ["company", "Company"],
  ["drawn_by", "Drawn by"],
  ["checked_by", "Checked by"],
] as const;

export function DrawingEditsPanel({
  drawing,
  picked,
  version,
}: {
  drawing: Drawing;
  picked: string | null;
  version: string; // the project state: the picked label's bars are read again when it changes
}) {
  const command = useGridsStoreysStore((s) => s.command);
  const send = (body: Command) => command(body);
  const [note, setNote] = useState("");
  const id = drawing.id;
  const item = drawing.views.flatMap((v) => v.items).find((i) => i.id === picked);
  const text = item?.type === "text" || item?.type === "dimension" ? item.text : null;
  const keyed = drawing.bar_key.find((k) => k.label === text);
  const block = drawing.title_block;

  return (
    <div className="flex flex-col gap-4 text-xs">
      {item && text !== null && (
        <section aria-label="Picked item" className="flex flex-col gap-1">
          <p aria-label="Picked label" className="font-mono text-sm">
            {text}
            {keyed && ` = ${keyed.full}`}
          </p>
          {(item.type === "text" || item.type === "dimension") && item.moved && (
            <Button
              onClick={() =>
                void send({ type: "reset_drawing_item", drawing_id: id, item_id: item.id })
              }
            >
              Reset position
            </Button>
          )}
          <p className="text-text-muted">Drag to move; arrow keys nudge (Shift: further).</p>
          {item.type === "text" && <BarChange drawingId={id} itemId={item.id} version={version} />}
        </section>
      )}
      <section aria-label="View scales" className="flex flex-col gap-1">
        {drawing.views.map((v) => (
          <Select
            key={v.id}
            label={v.title}
            value={String(v.scale)}
            onChange={(e) =>
              void send({
                type: "set_view_scale",
                drawing_id: id,
                view_id: v.id,
                scale: Number(e.target.value),
              })
            }
            options={v.allowed_scales.map((n) => ({
              value: String(n),
              label: `1:${n}${n === v.default_scale ? " (default)" : ""}`,
            }))}
          />
        ))}
      </section>
      <section aria-label="Notes" className="flex flex-col gap-1">
        <ol aria-label="Generated notes" className="list-decimal pl-5">
          {drawing.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ol>
        {drawing.engineer_notes.map((n) => (
          <div
            key={n.id}
            className="flex items-end gap-1 [&>:first-child]:min-w-0 [&>:first-child]:flex-1"
          >
            <CommitText
              label={`Note ${n.id}`}
              value={n.text}
              maxLength={200}
              onCommit={(value) =>
                value === ""
                  ? undefined
                  : send({ type: "edit_drawing_note", drawing_id: id, note_id: n.id, text: value })
              }
            />
            <Button
              variant="danger"
              aria-label={`Delete note ${n.id}`}
              onClick={() =>
                void send({ type: "delete_drawing_note", drawing_id: id, note_id: n.id })
              }
            >
              Delete
            </Button>
          </div>
        ))}
        <div className="flex items-end gap-1">
          <Input
            className="flex-1"
            label="New note"
            value={note}
            maxLength={200}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button
            disabled={note.trim() === ""}
            onClick={() =>
              void send({ type: "add_drawing_note", drawing_id: id, text: note.trim() }).then(
                (ok) => ok && setNote(""),
              )
            }
          >
            Add note
          </Button>
        </div>
      </section>
      <section aria-label="Title block" className="flex flex-col gap-1">
        <h3 className="text-text-muted">This drawing (empty: generated)</h3>
        <Select
          label="Status"
          value={block.status}
          options={STATUSES.map((value) => ({ value, label: value }))}
          onChange={(e) =>
            void send({
              type: "set_drawing_title",
              drawing_id: id,
              status: e.target.value as (typeof STATUSES)[number],
            })
          }
        />
        {DRAWING_FIELDS.map(([field, label]) => (
          <CommitText
            key={field}
            label={label}
            value={block[field]}
            maxLength={200}
            onCommit={(value) =>
              send({
                type: "set_drawing_title",
                drawing_id: id,
                [field]: value === "" ? null : value,
              })
            }
          />
        ))}
        <h3 className="text-text-muted">Project (every drawing)</h3>
        {PROJECT_FIELDS.map(([field, label]) => (
          <CommitText
            key={field}
            label={label}
            value={block[field]}
            maxLength={200}
            onCommit={(value) => {
              // the client marks every field required: send them all, one changed
              const fields = {
                company: block.company,
                drawn_by: block.drawn_by,
                checked_by: block.checked_by,
              };
              fields[field] = value;
              return send({ type: "set_title_block", ...fields });
            }}
          />
        ))}
      </section>
    </div>
  );
}
