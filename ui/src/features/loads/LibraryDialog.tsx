// The loads library (spec 14 step 2b): named presets of area loads (one kN/m² value per
// ticked load type, never wind). Applying a preset copies its values onto the selected
// slabs; editing a preset changes only the preset; "Reapply" shows the engine's dry run (the
// slabs and loads it replaces) and then replaces them in one undo step; deleting a preset
// keeps the loads, unlinked. Every value shown is the engine's text.
import { useState } from "react";
import { Button } from "../../components/Button";
import { Input } from "../../components/Input";
import { Modal } from "../../components/Modal";
import { NumberInput } from "../../components/NumberInput";
import { useGridsStoreysStore, type PresetPreview } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { targetsFor, type LoadTypeId } from "./loadTargets";
import { useLoadsStore, type LoadsList } from "./loadsStore";

type Preset = LoadsList["presets"][number];
type Draft = {
  id: string | null;
  name: string;
  values: Partial<Record<LoadTypeId, number | null>>;
};

export function LibraryDialog() {
  const open = useLoadsStore((s) => s.dialog === "library");
  if (!open) return null;
  return <Library />;
}

function Library() {
  const setDialog = useLoadsStore((s) => s.setDialog);
  const loads = useLoadsStore((s) => s.loads);
  const combinations = useLoadsStore((s) => s.combinations);
  const command = useLoadsStore((s) => s.command);
  const view = useGridsStoreysStore((s) => s.view);
  const previewReapply = useGridsStoreysStore((s) => s.previewReapply);
  const selected = selectedOfKind(
    useSelectionStore((s) => s.selectedIds),
    "element",
  );
  const [draft, setDraft] = useState<Draft | null>(null);
  const [preview, setPreview] = useState<PresetPreview | null>(null);
  if (loads === null || combinations === null) return null;
  const types = combinations.load_types.filter((t) => t.selected && t.id !== "wind");
  const slabs = view === null ? null : targetsFor(view, selected, "area");
  const close = () => setDialog(null);

  const items = (d: Draft) =>
    types.flatMap((t) => {
      const value = d.values[t.id];
      return value === null || value === undefined
        ? []
        : [{ load_type: t.id, value_kN_per_m2: value }];
    });
  const save = async (d: Draft) => {
    const body =
      d.id === null
        ? { type: "add_preset" as const, name: d.name, items: items(d) }
        : { type: "edit_preset" as const, id: d.id, name: d.name, items: items(d) };
    if (await command(body)) setDraft(null);
  };
  const editDraft = (p: Preset): Draft => ({
    id: p.id,
    name: p.name,
    values: Object.fromEntries(p.items.map((i) => [i.load_type, i.value_kN_per_m2])),
  });
  const reapply = async (id: string) => {
    if (await command({ type: "reapply_preset", id, dry_run: false })) setPreview(null);
  };

  return (
    <Modal
      open
      onOpenChange={(next) => !next && close()}
      title="Loads library"
      description="Presets are copied onto slabs; editing a preset does not change loads already applied (use Reapply)."
      footer={<Button onClick={close}>Close</Button>}
    >
      <div className="flex max-h-[60vh] flex-col gap-3 overflow-auto text-sm">
        {loads.presets.length === 0 && <p className="text-text-muted">No presets yet.</p>}
        <ul className="flex flex-col gap-2">
          {loads.presets.map((p) => (
            <li
              key={p.id}
              aria-label={`Preset ${p.name}`}
              className="flex flex-col gap-1 rounded border border-border p-2"
            >
              <p>
                <span className="font-medium">{p.name}</span>{" "}
                <span className="font-mono text-xs">
                  {p.items.map((i) => `${i.name} ${i.value_text}`).join(" · ")} kN/m²
                </span>
              </p>
              <p className="text-xs text-text-muted">
                {p.used_by.length === 0 ? "Not applied" : `Applied to ${p.used_by.join(", ")}`}
              </p>
              <div className="flex flex-wrap gap-1">
                <Button
                  disabled={slabs === null}
                  title={slabs === null ? "Select slabs on the plan" : undefined}
                  onClick={() =>
                    slabs && void command({ type: "apply_preset", id: p.id, slab_ids: slabs.ids })
                  }
                >
                  {slabs === null ? "Apply to selected slabs" : `Apply to ${slabs.ids.join(", ")}`}
                </Button>
                <Button onClick={() => setDraft(editDraft(p))}>Edit</Button>
                <Button
                  disabled={p.used_by.length === 0}
                  onClick={() => void previewReapply(p.id).then(setPreview)}
                >
                  Reapply…
                </Button>
                <Button
                  variant="danger"
                  onClick={() => void command({ type: "delete_preset", id: p.id })}
                >
                  Delete
                </Button>
              </div>
              {preview !== null && preview.preset_id === p.id && (
                <div role="alert" className="flex flex-wrap items-center gap-2 text-xs">
                  <span>
                    Replaces {preview.removed.length} loads on {preview.slabs.join(", ")} with{" "}
                    {preview.added} from {p.name}. You can undo this with Ctrl+Z.
                  </span>
                  <Button variant="primary" onClick={() => void reapply(p.id)}>
                    Reapply
                  </Button>
                  <Button onClick={() => setPreview(null)}>Cancel</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {draft === null ? (
          <div>
            <Button onClick={() => setDraft({ id: null, name: "", values: {} })}>New preset</Button>
          </div>
        ) : (
          <PresetForm
            draft={draft}
            types={types}
            canSave={draft.name.trim() !== "" && items(draft).length > 0}
            onChange={setDraft}
            onSave={() => void save(draft)}
            onCancel={() => setDraft(null)}
          />
        )}
      </div>
    </Modal>
  );
}

function PresetForm({
  draft,
  types,
  canSave,
  onChange,
  onSave,
  onCancel,
}: {
  draft: Draft;
  types: { id: LoadTypeId; name: string }[];
  canSave: boolean;
  onChange: (draft: Draft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  return (
    <fieldset
      aria-label={draft.id === null ? "New preset" : `Edit ${draft.name}`}
      className="flex flex-col gap-2 rounded border border-border p-2"
    >
      <Input
        label="Preset name"
        value={draft.name}
        onChange={(event) => onChange({ ...draft, name: event.target.value })}
      />
      {types.map((t) => (
        <NumberInput
          key={t.id}
          label={t.name}
          unit="kN/m²"
          value={draft.values[t.id] ?? null}
          onChange={(value) => onChange({ ...draft, values: { ...draft.values, [t.id]: value } })}
        />
      ))}
      <div className="flex gap-1">
        <Button variant="primary" disabled={!canSave} onClick={onSave}>
          {draft.id === null ? "Add preset" : "Save preset"}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </fieldset>
  );
}
