// Storeys, shown top-down (roof first) and stored bottom-up (founder). Name and height are
// edited here; levels are the engine's, read-only. Move up = higher in the building.
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { Input } from "../../components/Input";
import { CommitMetres, CommitText } from "../project/CommitFields";
import { ConfirmDelete } from "./ConfirmDelete";
import { useGridsStoreysStore, type StoreyView } from "./gridsStoreysStore";

const DECIMAL = /^(\d+\.?\d*|\.\d+)$/;

/** Stored order with storey `index` swapped with the one `step` places above it. */
function reordered(storeys: StoreyView[], index: number, step: 1 | -1): string[] {
  const ids = storeys.map((s) => s.id);
  const other = index + step;
  const [a, b] = [ids[index], ids[other]];
  if (a === undefined || b === undefined) return ids;
  ids[index] = b;
  ids[other] = a;
  return ids;
}

export function StoreyTable({ storeys, unit }: { storeys: StoreyView[]; unit: string }) {
  const { updateStorey, deleteStorey, orderStoreys, addStorey } = useGridsStoreysStore();
  const [deleting, setDeleting] = useState<StoreyView | null>(null);
  const topDown = storeys.map((storey, index) => ({ storey, index })).reverse();

  return (
    <div className="flex flex-col gap-2">
      <table className="w-full text-sm">
        <caption className="sr-only">Storeys, top first</caption>
        <thead className="text-left text-xs text-text-muted">
          <tr>
            <th className="font-normal whitespace-nowrap">Name</th>
            <th className="w-32 font-normal whitespace-nowrap">Height ({unit})</th>
            <th className="w-28 text-right font-normal whitespace-nowrap">Level (m)</th>
            <th className="w-28 font-normal">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {topDown.map(({ storey, index }) => (
            <tr key={storey.id} className="border-t border-border">
              <td className="py-1 pr-2">
                <CommitText
                  label={`Name of ${storey.name}`}
                  hideLabel
                  value={storey.name}
                  maxLength={200}
                  onCommit={(name) => updateStorey(storey.id, name, storey.height)}
                />
              </td>
              <td className="py-1 pr-2">
                <CommitMetres
                  label={`Height of ${storey.name}`}
                  hideLabel
                  unit={unit}
                  text={storey.height_text}
                  onCommit={(height) => updateStorey(storey.id, storey.name, height)}
                />
              </td>
              <td
                className="py-1 pr-2 text-right font-mono tabular-nums"
                aria-label={`Level of ${storey.name}`}
              >
                {storey.level_text}
              </td>
              <td className="py-1 whitespace-nowrap">
                <IconButton
                  icon={ArrowUp}
                  label={`Move ${storey.name} up`}
                  disabled={index === storeys.length - 1}
                  onClick={() => void orderStoreys(reordered(storeys, index, 1))}
                />
                <IconButton
                  icon={ArrowDown}
                  label={`Move ${storey.name} down`}
                  disabled={index === 0}
                  onClick={() => void orderStoreys(reordered(storeys, index, -1))}
                />
                <IconButton
                  icon={Trash2}
                  label={`Delete ${storey.name}`}
                  onClick={() => setDeleting(storey)}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {storeys.length === 0 && <p className="text-sm text-text-muted">No storeys yet.</p>}
      <AddStorey onAdd={addStorey} unit={unit} />
      <ConfirmDelete
        what={deleting ? `storey ${deleting.name}` : null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => {
          if (deleting) void deleteStorey(deleting.id);
          setDeleting(null);
        }}
      />
    </div>
  );
}

interface AddStoreyProps {
  onAdd: (name: string, height: number) => Promise<boolean>;
  unit: string;
}

function AddStorey({ onAdd, unit }: AddStoreyProps) {
  const [name, setName] = useState("");
  const [height, setHeight] = useState("");
  const ready = name.trim() !== "" && DECIMAL.test(height.trim());
  const add = async () => {
    if (ready && (await onAdd(name.trim(), Number(height.trim())))) {
      setName("");
      setHeight("");
    }
  };
  return (
    <div className="flex flex-wrap items-end gap-2">
      <Input
        label="New storey name"
        className="min-w-32 flex-1"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <Input
        label="Height"
        unit={unit}
        className="w-32"
        inputMode="decimal"
        value={height}
        onChange={(e) => setHeight(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && void add()}
      />
      <Button disabled={!ready} onClick={() => void add()}>
        Add storey on top
      </Button>
    </div>
  );
}
