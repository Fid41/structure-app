// The loads on the selected element (spec 14 step 2a), in the Properties panel on the Loads
// tab: type, the engine's value text and description; the value and the description are
// edited on blur or Enter (one engine command each), and a load can be deleted. Values are
// shown as the engine sent them.
import { Trash2 } from "lucide-react";
import { useState, type KeyboardEvent } from "react";
import { IconButton } from "../../components/IconButton";
import { Input } from "../../components/Input";
import { NumberInput } from "../../components/NumberInput";
import { useLayoutStore } from "../shell/layoutStore";
import { loadsOn, useLoadsStore, type LoadOut } from "./loadsStore";

export function ElementLoads({ ids }: { ids: string[] }) {
  const onLoads = useLayoutStore((s) => s.mainView === "loads");
  const list = useLoadsStore((s) => s.loads);
  const [only] = ids;
  if (!onLoads || list === null || ids.length !== 1 || only === undefined) return null;
  const loads = loadsOn(list, only);
  return (
    <section aria-label="Loads" className="flex flex-col gap-2 border-t border-border pt-3">
      <h4 className="text-xs font-semibold text-text-muted">Loads</h4>
      {loads.length === 0 ? (
        <p className="text-xs text-text-muted">No loads on {only}.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {loads.map((load) => (
            <LoadRow key={load.id} load={load} />
          ))}
        </ul>
      )}
    </section>
  );
}

const onEnter = (commit: () => void) => (event: KeyboardEvent<HTMLInputElement>) => {
  if (event.key === "Enter") commit();
};

function LoadRow({ load }: { load: LoadOut }) {
  const command = useLoadsStore((s) => s.command);
  const [value, setValue] = useState<number | null>(load.value);
  const [description, setDescription] = useState(load.description);
  const [shown, setShown] = useState(load);
  if (shown !== load) {
    // the engine's new state (or a refused edit) replaces what was typed
    setShown(load);
    setValue(load.value);
    setDescription(load.description);
  }
  const commitValue = () => {
    if (value === null || value === load.value) setValue(load.value);
    else void command({ type: "edit_loads", ids: [load.id], value });
  };
  const commitDescription = () => {
    if (description !== load.description)
      void command({ type: "edit_loads", ids: [load.id], description });
  };
  const where = load.position_text !== null ? ` at ${load.position_text}` : "";
  return (
    <li
      aria-label={`Load ${load.id}`}
      className="flex flex-col gap-1 rounded border border-border p-2"
    >
      <div className="flex items-center justify-between gap-2 text-xs">
        <span>
          <span className="font-mono">{load.id}</span> · {load.load_type_name} ·{" "}
          <span className="font-mono">
            {load.value_text} {load.unit}
          </span>
          {where}
          {load.storey_id !== null ? ` · storey ${load.storey_id}` : ""}
        </span>
        <IconButton
          icon={Trash2}
          label={`Delete load ${load.id}`}
          onClick={() => void command({ type: "delete_loads", ids: [load.id] })}
        />
      </div>
      <NumberInput
        label={`Value of ${load.id}`}
        unit={load.unit}
        value={value}
        onChange={setValue}
        onBlur={commitValue}
        onKeyDown={onEnter(commitValue)}
      />
      <Input
        label={`Description of ${load.id}`}
        value={description}
        onChange={(event) => setDescription(event.target.value)}
        onBlur={commitDescription}
        onKeyDown={onEnter(commitDescription)}
      />
    </li>
  );
}
