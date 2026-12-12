// Soils page (spec 10 step 4b): soil profiles as an editable table plus an add row, like
// Grids & Storeys. Depths are below the base level of the lowest storey, in the project
// length unit; the engine stores whole mm and sends the display text (depths, levels,
// "150.0 kPa"). A cell commits on Enter or blur and sends ONLY its field (founder); a
// cleared depth sends null. Adding sends every field, null for an empty depth. A soil that
// foundations use cannot be deleted (the engine's `used_by` gives the reason).
import { Trash2 } from "lucide-react";
import { useState, type KeyboardEvent } from "react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { Input } from "../../components/Input";
import { Select } from "../../components/Select";
import { ConfirmDelete } from "../grids-storeys/ConfirmDelete";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { CommitText } from "../project/CommitFields";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";

type Soil = ModelView["soils"][number];
type SoilField =
  "bearing_capacity_kPa" | "unit_weight_kN_per_m3" | "founding_depth" | "groundwater_depth";

const DECIMAL = /^(\d+\.?\d*|\.\d+)$/;

/** A number as typed, or null for an empty field; undefined when it is not a number. */
function typed(text: string): number | null | undefined {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  return DECIMAL.test(trimmed) ? Number(trimmed) : undefined;
}

export function SoilsScreen() {
  const soils = useGridsStoreysStore((s) => s.view?.soils ?? []);
  const unit = useGridsStoreysStore((s) => s.view?.length_unit_label ?? "mm");
  const command = useGridsStoreysStore((s) => s.command);
  const [deleting, setDeleting] = useState<Soil | null>(null);
  // A soil chosen in the model explorer ("soil:SP1") is highlighted here.
  const selected = selectedOfKind(
    useSelectionStore((s) => s.selectedIds),
    "soil",
  );
  const edit = (id: string, fields: Record<string, string | number | null>) =>
    command({ type: "edit_soil", id, ...fields });

  return (
    <section
      aria-label="Soils"
      className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-auto p-4"
    >
      <header>
        <h2 className="text-base font-semibold">Soil profiles</h2>
        <p className="text-xs text-text-muted">
          Depths are below the base level of the lowest storey ({unit}).
        </p>
      </header>
      <div className="relative min-w-0 overflow-x-auto">
        <table className="w-full min-w-[71rem] table-fixed text-sm">
          <caption className="sr-only">Soil profiles</caption>
          <thead className="text-left text-xs text-text-muted">
            <tr>
              <th className="w-14 font-normal">ID</th>
              <th className="w-48 font-normal">Name</th>
              <th className="w-44 font-normal whitespace-nowrap">Allowable bearing (kPa)</th>
              <th className="w-28 font-normal">Basis</th>
              <th className="w-36 font-normal whitespace-nowrap">Unit weight (kN/m³)</th>
              <th className="w-40 font-normal whitespace-nowrap">Founding depth ({unit})</th>
              <th className="w-40 font-normal whitespace-nowrap">Groundwater depth ({unit})</th>
              <th className="w-24 font-normal">Used by</th>
              <th className="w-10 font-normal">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {soils.map((soil) => (
              <tr
                key={soil.id}
                aria-selected={selected.includes(soil.id)}
                className={`border-t border-border align-top ${
                  selected.includes(soil.id) ? "bg-selection" : ""
                }`}
              >
                <td className="py-1 pr-2 font-mono">{soil.id}</td>
                <td className="py-1 pr-2">
                  <CommitText
                    label={`Name of ${soil.id}`}
                    hideLabel
                    value={soil.name}
                    maxLength={200}
                    onCommit={(name) =>
                      name === "" ? Promise.resolve(false) : edit(soil.id, { name })
                    }
                  />
                </td>
                <NumberCell soil={soil} field="bearing_capacity_kPa" onEdit={edit} />
                <td className="py-1 pr-2">
                  <Select
                    label={`Allowable basis of ${soil.id}`}
                    hideLabel
                    value={soil.allowable_basis}
                    options={BASES}
                    onChange={(e) => void edit(soil.id, { allowable_basis: e.target.value })}
                  />
                </td>
                <NumberCell soil={soil} field="unit_weight_kN_per_m3" onEdit={edit} />
                <NumberCell soil={soil} field="founding_depth" onEdit={edit} unit={unit} />
                <NumberCell soil={soil} field="groundwater_depth" onEdit={edit} unit={unit} />
                <td className="py-1 pr-2 font-mono" aria-label={`Used by (${soil.id})`}>
                  {soil.used_by.length === 0 ? "–" : soil.used_by.join(", ")}
                </td>
                <td className="py-1">
                  <IconButton
                    icon={Trash2}
                    label={
                      soil.used_by.length === 0
                        ? `Delete ${soil.id}`
                        : `Delete ${soil.id} (used by ${soil.used_by.join(", ")})`
                    }
                    disabled={soil.used_by.length > 0}
                    onClick={() => setDeleting(soil)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {soils.length === 0 && (
        <p className="text-sm text-text-muted">No soil profiles yet. Foundations need one.</p>
      )}
      <AddSoil unit={unit} />
      <ConfirmDelete
        what={deleting ? `soil ${deleting.id} (${deleting.name})` : null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => {
          if (deleting) void command({ type: "delete_soil", id: deleting.id });
          setDeleting(null);
        }}
      />
    </section>
  );
}

const CELL_LABEL: Record<SoilField, string> = {
  bearing_capacity_kPa: "Allowable bearing pressure",
  unit_weight_kN_per_m3: "Unit weight",
  founding_depth: "Founding depth",
  groundwater_depth: "Groundwater depth",
};
/** Gross (the default, conservative) or net of the overburden removed (spec 22, founder). */
const BASES = [
  { value: "gross", label: "Gross" },
  { value: "net", label: "Net" },
];

const DEPTH_FIELDS: readonly SoilField[] = ["founding_depth", "groundwater_depth"];

/** The engine's text for a cell: depths as display text, the others as stored. */
function cellText(soil: Soil, field: SoilField): string {
  if (field === "founding_depth") return soil.founding_depth_text ?? "";
  if (field === "groundwater_depth") return soil.groundwater_depth_text ?? "";
  return String(soil[field]);
}

/** One number cell: on Enter or blur a changed number sends only this field; clearing a
 * depth sends null; anything else shows the saved value again. Depths show the engine's
 * level text below. */
function NumberCell({
  soil,
  field,
  unit,
  onEdit,
}: {
  soil: Soil;
  field: SoilField;
  unit?: string;
  onEdit: (id: string, fields: Record<string, number | null>) => Promise<boolean>;
}) {
  const saved = cellText(soil, field);
  const [entry, setEntry] = useState(saved);
  const [shown, setShown] = useState(saved);
  if (saved !== shown) {
    setShown(saved);
    setEntry(saved);
  }
  const clearable = DEPTH_FIELDS.includes(field);
  const commit = () => {
    if (entry.trim() === saved) return;
    const value = typed(entry);
    if (value === undefined || (value === null && !clearable)) {
      setEntry(saved);
      return;
    }
    void onEdit(soil.id, { [field]: value }).then((ok) => !ok && setEntry(saved));
  };
  const level =
    field === "founding_depth"
      ? soil.founding_level_text
      : field === "groundwater_depth"
        ? soil.groundwater_level_text
        : null;
  return (
    <td className="py-1 pr-2">
      <Input
        label={`${CELL_LABEL[field]} of ${soil.id}`}
        hideLabel
        unit={unit}
        value={entry}
        inputMode="decimal"
        autoComplete="off"
        onChange={(event) => setEntry(event.target.value)}
        onBlur={commit}
        onKeyDown={(event: KeyboardEvent<HTMLInputElement>) => event.key === "Enter" && commit()}
      />
      {level !== null && (
        <span
          className="font-mono text-xs text-text-muted tabular-nums"
          aria-label={`${CELL_LABEL[field]} level of ${soil.id}`}
        >
          {level}
        </span>
      )}
    </td>
  );
}

/** The add row: name, bearing pressure and unit weight are needed; empty depths send null. */
function AddSoil({ unit }: { unit: string }) {
  const command = useGridsStoreysStore((s) => s.command);
  const [name, setName] = useState("");
  const [bearing, setBearing] = useState("");
  const [weight, setWeight] = useState("");
  const [founding, setFounding] = useState("");
  const [groundwater, setGroundwater] = useState("");
  const [basis, setBasis] = useState<"gross" | "net">("gross");
  const b = typed(bearing);
  const w = typed(weight);
  const f = typed(founding);
  const g = typed(groundwater);
  const ready =
    name.trim() !== "" &&
    typeof b === "number" &&
    typeof w === "number" &&
    f !== undefined &&
    g !== undefined;
  const add = async () => {
    if (!ready) return;
    const ok = await command({
      type: "add_soil",
      name: name.trim(),
      bearing_capacity_kPa: b,
      unit_weight_kN_per_m3: w,
      founding_depth: f,
      groundwater_depth: g,
      allowable_basis: basis,
    });
    if (ok) {
      setName("");
      setBearing("");
      setWeight("");
      setFounding("");
      setGroundwater("");
    }
  };
  const onEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") void add();
  };
  const field = "min-w-28 flex-1";
  return (
    <fieldset className="flex flex-wrap items-end gap-2">
      <legend className="mb-1 text-xs text-text-muted">New soil profile</legend>
      <Input
        label="Name"
        className="min-w-32 flex-1"
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={onEnter}
      />
      <Input
        label="Allowable bearing"
        unit="kPa"
        className={field}
        inputMode="decimal"
        value={bearing}
        onChange={(e) => setBearing(e.target.value)}
        onKeyDown={onEnter}
      />
      <Select
        label="Allowable basis"
        value={basis}
        options={BASES}
        onChange={(e) => setBasis(e.target.value === "net" ? "net" : "gross")}
      />
      <Input
        label="Unit weight"
        unit="kN/m³"
        className={field}
        inputMode="decimal"
        value={weight}
        onChange={(e) => setWeight(e.target.value)}
        onKeyDown={onEnter}
      />
      <Input
        label="Founding depth"
        unit={unit}
        className={field}
        inputMode="decimal"
        value={founding}
        onChange={(e) => setFounding(e.target.value)}
        onKeyDown={onEnter}
      />
      <Input
        label="Groundwater depth"
        unit={unit}
        className={field}
        inputMode="decimal"
        value={groundwater}
        onChange={(e) => setGroundwater(e.target.value)}
        onKeyDown={onEnter}
      />
      <Button disabled={!ready} onClick={() => void add()}>
        Add soil profile
      </Button>
    </fieldset>
  );
}
