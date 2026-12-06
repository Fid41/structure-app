// Assign a load to the selected elements (spec 14 step 2a): an area load on slabs, a full-
// length line load on beams (a value, or the wall helper: height × thickness × unit weight,
// or height × weight per m², less openings), a point load on one beam (position from its
// start) or one column (at a storey). The UI sends what was typed; the engine converts,
// checks and computes (the wall load's value appears in the loads list from the engine).
import { useState } from "react";
import { Button } from "../../components/Button";
import { Input } from "../../components/Input";
import { Modal } from "../../components/Modal";
import { NumberInput } from "../../components/NumberInput";
import { Select } from "../../components/Select";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useLoadsStore, type LoadKind } from "./loadsStore";
import { targetsFor, type LoadTypeId } from "./loadTargets";

const TITLES: Record<LoadKind, string> = {
  area: "Area load",
  line: "Line load",
  point: "Point load",
};
const UNITS: Record<LoadKind, string> = { area: "kN/m²", line: "kN/m", point: "kN" };
// The type offered first (the engineer changes it): a floor load is usually imposed, a wall
// on a beam superimposed dead.
const FIRST_CHOICE: Record<LoadKind, LoadTypeId[]> = {
  area: ["imposed", "superimposed_dead", "dead"],
  line: ["superimposed_dead", "dead", "imposed"],
  point: ["imposed", "dead"],
};

export function AssignLoadDialog() {
  const dialog = useLoadsStore((s) => s.dialog);
  if (dialog !== "area" && dialog !== "line" && dialog !== "point") return null;
  return <AssignForm kind={dialog} />;
}

function AssignForm({ kind }: { kind: LoadKind }) {
  const setDialog = useLoadsStore((s) => s.setDialog);
  const loads = useLoadsStore((s) => s.loads);
  const combinations = useLoadsStore((s) => s.combinations);
  const command = useLoadsStore((s) => s.command);
  const view = useGridsStoreysStore((s) => s.view);
  const selected = selectedOfKind(
    useSelectionStore((s) => s.selectedIds),
    "element",
  );
  const targets = view === null ? null : targetsFor(view, selected, kind);
  const types = (combinations?.load_types ?? []).filter((t) => t.selected && t.id !== "wind");
  const [loadType, setLoadType] = useState<LoadTypeId>(
    () =>
      types.find((t) => t.id === FIRST_CHOICE[kind].find((id) => types.some((u) => u.id === id)))
        ?.id ??
      types[0]?.id ??
      "dead",
  );
  const [value, setValue] = useState<number | null>(null);
  const [description, setDescription] = useState("");
  const [position, setPosition] = useState<number | null>(null);
  const columnStoreys = targets?.columnStoreys ?? [];
  const current = useEditorStore.getState().currentStoreyId;
  const [chosenStorey, setStorey] = useState<string | null>(null);
  // The chosen storey while the column spans it; else (none chosen, or the selection moved to
  // another column while the dialog was open) the current storey if spanned, else the lowest.
  const storey = columnStoreys.some((s) => s.id === chosenStorey)
    ? (chosenStorey ?? "")
    : (columnStoreys.find((s) => s.id === current)?.id ?? columnStoreys[0]?.id ?? "");
  const last = loads?.wall_helper_last ?? null;
  const [wallMode, setWallMode] = useState<"none" | "unit_weight" | "area_weight">("none");
  const [height, setHeight] = useState<number | null>(last?.height ?? null);
  const [thickness, setThickness] = useState<number | null>(last?.thickness_mm ?? null);
  const [unitWeight, setUnitWeight] = useState<number | null>(last?.unit_weight_kN_per_m3 ?? null);
  const [areaWeight, setAreaWeight] = useState<number | null>(last?.weight_kN_per_m2 ?? null);
  const [openings, setOpenings] = useState<number | null>(last?.openings_percent ?? 0);
  if (targets === null || loads === null) return null;
  const lengthUnit = loads.length_unit_label;
  const close = () => setDialog(null);

  const body = () => {
    if (kind === "area")
      return value === null
        ? null
        : {
            type: "add_area_loads" as const,
            slab_ids: targets.ids,
            load_type: loadType,
            value_kN_per_m2: value,
            description,
          };
    if (kind === "line") {
      if (wallMode === "none")
        return value === null
          ? null
          : {
              type: "add_line_loads" as const,
              target_ids: targets.ids,
              load_type: loadType,
              value_kN_per_m: value,
              description,
            };
      if (height === null) return null;
      const extra = { openings_percent: openings ?? 0 };
      const wall =
        wallMode === "unit_weight"
          ? thickness === null || unitWeight === null
            ? null
            : {
                mode: wallMode,
                height,
                thickness_mm: thickness,
                unit_weight_kN_per_m3: unitWeight,
                ...extra,
              }
          : areaWeight === null
            ? null
            : { mode: wallMode, height, weight_kN_per_m2: areaWeight, ...extra };
      return wall === null
        ? null
        : {
            type: "add_line_loads" as const,
            target_ids: targets.ids,
            load_type: loadType,
            wall,
            description,
          };
    }
    if (value === null) return null;
    const at = targets.pointOnColumn
      ? { storey_id: storey }
      : position === null
        ? null
        : { position };
    if (at === null) return null;
    return {
      type: "add_point_load" as const,
      target_id: targets.ids[0] ?? "",
      load_type: loadType,
      value_kN: value,
      ...at,
      description,
    };
  };
  const request = body();
  const submit = async () => {
    if (request !== null && (await command(request))) close();
  };

  return (
    <Modal
      open
      onOpenChange={(next) => !next && close()}
      title={TITLES[kind]}
      description={`On ${targets.ids.join(", ")}. You can undo this with Ctrl+Z.`}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button variant="primary" disabled={request === null} onClick={() => void submit()}>
            Add
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <Select
          label="Load type"
          value={loadType}
          options={types.map((t) => ({ value: t.id, label: t.name }))}
          onChange={(event) =>
            setLoadType(types.find((t) => t.id === event.target.value)?.id ?? loadType)
          }
        />
        {kind === "line" && (
          <Select
            label="Load from"
            value={wallMode}
            options={[
              { value: "none", label: "A value" },
              { value: "unit_weight", label: "Wall: height × thickness × unit weight" },
              { value: "area_weight", label: "Wall: height × weight per m²" },
            ]}
            onChange={(event) => setWallMode(event.target.value as typeof wallMode)}
          />
        )}
        {(kind !== "line" || wallMode === "none") && (
          <NumberInput label="Value" unit={UNITS[kind]} value={value} onChange={setValue} />
        )}
        {kind === "line" && wallMode !== "none" && (
          <>
            <NumberInput
              label="Wall height"
              unit={lengthUnit}
              value={height}
              onChange={setHeight}
            />
            {wallMode === "unit_weight" ? (
              <>
                <NumberInput
                  label="Thickness"
                  unit="mm"
                  value={thickness}
                  onChange={setThickness}
                />
                <NumberInput
                  label="Unit weight"
                  unit="kN/m³"
                  value={unitWeight}
                  onChange={setUnitWeight}
                />
              </>
            ) : (
              <NumberInput
                label="Weight per m²"
                unit="kN/m²"
                value={areaWeight}
                onChange={setAreaWeight}
              />
            )}
            <NumberInput label="Openings" unit="%" value={openings} onChange={setOpenings} />
          </>
        )}
        {kind === "point" && !targets.pointOnColumn && (
          <NumberInput
            label="Position from the beam start"
            unit={lengthUnit}
            value={position}
            onChange={setPosition}
          />
        )}
        {kind === "point" && targets.pointOnColumn && (
          <Select
            label="At storey"
            value={storey}
            options={columnStoreys.map((s) => ({ value: s.id, label: s.name }))}
            onChange={(event) => setStorey(event.target.value)}
          />
        )}
        <Input
          label="Description"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </div>
    </Modal>
  );
}
