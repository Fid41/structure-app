// The underlay dialog (spec 11 step 2b). Import: choose a DXF, wait for the engine's inspect
// (Cancel), choose units if the file has none, tick layers, click the base point on the
// drawing, choose the grid intersection it goes on, the rotation, the opacity and the
// storeys; a storey that already has one needs "Replace". Edit (the shown storey has an
// underlay): placement (base point, intersection, rotation) is undoable; layers and opacity
// are view settings sent at once; Remove. Every number and text comes from the engine.
import { useState } from "react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Modal } from "../../components/Modal";
import { NumberInput } from "../../components/NumberInput";
import { Select } from "../../components/Select";
import { useCanvasStore } from "../canvas/canvasStore";
import { unionExtent } from "../canvas/transform";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import type { PreparedGeometry } from "./geometry";
import { UnderlayPreview, type BasePoint } from "./UnderlayPreview";
import { useUnderlayStore, type Units } from "./underlayStore";

type Underlay = ModelView["underlays"][number];
type Intersection = ModelView["intersections"][number];
type Layer = { name: string; visible_in_file: boolean; entity_count: number };

const DEFAULT_OPACITY_percent = 40; // the engine's default view opacity (model/underlays.py)
const UNITS: Units[] = ["mm", "cm", "m"];

export function UnderlayDialog() {
  const mode = useUnderlayStore((s) => s.mode);
  const close = useUnderlayStore((s) => s.close);
  const view = useGridsStoreysStore((s) => s.view);
  if (mode === null) return null;
  const underlay =
    mode.kind === "edit" ? view?.underlays.find((u) => u.id === mode.underlayId) : null;
  return (
    <Modal
      open
      onOpenChange={(next) => !next && void close()}
      title={underlay ? `Underlay on ${underlay.storey_name}` : "Import underlay"}
    >
      {underlay ? <EditForm underlay={underlay} /> : mode.kind === "import" && <ImportForm />}
    </Modal>
  );
}

/** Which of the preview's layer indices are shown, from layer names. */
function visibleIndices(prepared: PreparedGeometry, hidden: ReadonlySet<string>): Set<number> {
  return new Set(prepared.layers.flatMap((name, i) => (hidden.has(name) ? [] : [i])));
}

function ImportForm() {
  const { job, preview, chooseFile, setUnits, cancelJob, importUnderlay } = useUnderlayStore();
  const view = useGridsStoreysStore((s) => s.view);
  const current = useEditorStore((s) => s.currentStoreyId);
  const storeys = view?.storeys ?? [];
  const inspection = job?.state === "done" ? job.inspection : null;
  const key = inspection?.inspection_id ?? "";
  // Choices for one inspection; a new file starts again from its defaults.
  const [hiddenFor, setHiddenFor] = useState<{ key: string; names: Set<string> } | null>(null);
  const [baseFor, setBaseFor] = useState<{ key: string; base: BasePoint } | null>(null);
  const [targetIndex, setTargetIndex] = useState(0);
  const [rotation, setRotation] = useState<number | null>(0);
  const [opacity, setOpacity] = useState(DEFAULT_OPACITY_percent);
  const [chosen, setChosen] = useState<string[]>(() => {
    const shown = shownStoreyId(current, storeys);
    return shown ? [shown] : [];
  });
  const [replaceOk, setReplaceOk] = useState(false);

  const layers: Layer[] = inspection?.layers ?? [];
  const hidden =
    hiddenFor?.key === key
      ? hiddenFor.names
      : new Set(layers.filter((l) => !l.visible_in_file).map((l) => l.name));
  const base = baseFor?.key === key ? baseFor.base : null;
  const prepared = preview !== null && preview.key === key ? preview.prepared : null;
  const intersections = view?.intersections ?? [];
  const target = intersections[targetIndex];
  const storeyIds = storeys.map((s) => s.id).filter((id) => chosen.includes(id)); // lowest first
  const taken = (view?.underlays ?? []).filter((u) => storeyIds.includes(u.storey_id));
  const ready =
    inspection !== null &&
    inspection !== undefined &&
    base !== null &&
    target !== undefined &&
    rotation !== null &&
    storeyIds.length > 0 &&
    (taken.length === 0 || replaceOk);

  const submit = async () => {
    if (!ready) return;
    const done = await importUnderlay({
      inspection_id: inspection.inspection_id,
      storey_ids: storeyIds,
      base_point: { geometry_x: base.point.x, geometry_y: base.point.y },
      target: { x_mm: target.point.x_mm, y_mm: target.point.y_mm },
      rotation_deg: rotation,
      hidden_layers: layers.filter((l) => hidden.has(l.name)).map((l) => l.name),
      opacity_percent: opacity,
      replace: taken.length > 0,
    });
    if (done) showImported(storeyIds);
  };

  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => void chooseFile()}>Choose file…</Button>
        {job && <span className="font-mono text-xs">{job.file_name}</span>}
        {job?.state === "running" && (
          <>
            <span role="status" className="text-text-muted">
              Reading ({job.phase ?? "starting"}, {job.entities_processed} entities)…
            </span>
            <Button onClick={() => void cancelJob()}>Cancel</Button>
          </>
        )}
        {job?.state === "cancelled" && <span className="text-text-muted">Cancelled</span>}
      </div>
      {job && (job.state === "needs_units" || job.can_change_units) && (
        <div className="w-48">
          <Select
            label="Drawing units"
            value={job.state === "needs_units" ? "" : (inspection?.units ?? "")}
            options={[
              ...(job.state === "needs_units" ? [{ value: "", label: "Choose units" }] : []),
              ...UNITS.map((u) => ({ value: u, label: u })),
            ]}
            onChange={(e) => e.target.value && void setUnits(e.target.value as Units)}
          />
        </div>
      )}
      {inspection && (
        <Notes
          lines={[
            inspection.units_warning,
            ...inspection.warnings,
            inspection.memory_text && `Reader memory: ${inspection.memory_text}`,
          ]}
        />
      )}
      {inspection && prepared && (
        <>
          <LayerList
            layers={layers}
            hidden={hidden}
            onChange={(names) => setHiddenFor({ key, names })}
          />
          <UnderlayPreview
            prepared={prepared}
            visible={visibleIndices(prepared, hidden)}
            base={base}
            onPick={(picked) => setBaseFor({ key, base: picked })}
          />
          <p className="text-xs text-text-muted">
            {base === null
              ? "Click the drawing to set the base point."
              : base.snapped
                ? "Base point: snapped to a drawing vertex."
                : "Base point: free point (not on a vertex)."}
          </p>
          <PlacementFields
            intersections={intersections}
            targetIndex={targetIndex}
            onTarget={setTargetIndex}
            rotation={rotation}
            onRotation={setRotation}
          />
          <OpacitySlider value={opacity} onChange={setOpacity} />
          <fieldset className="flex flex-wrap gap-3">
            <legend className="mb-1 text-xs text-text-muted">Storeys</legend>
            {[...storeys].reverse().map((s) => (
              <Checkbox
                key={s.id}
                label={s.name}
                checked={chosen.includes(s.id)}
                onChange={(e) =>
                  setChosen(e.target.checked ? [...chosen, s.id] : chosen.filter((x) => x !== s.id))
                }
              />
            ))}
          </fieldset>
          {taken.length > 0 && (
            <Checkbox
              label={`Replace the underlay on ${taken.map((u) => `${u.storey_name} (${u.file_name})`).join(", ")}`}
              checked={replaceOk}
              onChange={(e) => setReplaceOk(e.target.checked)}
            />
          )}
          <div>
            <Button variant="primary" disabled={!ready} onClick={() => void submit()}>
              Import
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function EditForm({ underlay }: { underlay: Underlay }) {
  const { preview, editUnderlay, setView, removeUnderlay } = useUnderlayStore();
  const view = useGridsStoreysStore((s) => s.view);
  const intersections = view?.intersections ?? [];
  const savedTarget = intersections.findIndex((i) => i.label === underlay.target_label);
  const [base, setBase] = useState<BasePoint | null>(null);
  const [targetIndex, setTargetIndex] = useState(savedTarget);
  const [rotation, setRotation] = useState<number | null>(underlay.rotation_deg);
  const [opacity, setOpacity] = useState(underlay.opacity_percent);
  const hidden = new Set(underlay.layers.filter((l) => !l.shown).map((l) => l.name));
  const prepared = preview?.key === underlay.drawing_id ? preview.prepared : null;
  const target = intersections[targetIndex];

  const changes = {
    ...(base ? { base_point: { geometry_x: base.point.x, geometry_y: base.point.y } } : {}),
    ...(target && targetIndex !== savedTarget
      ? { target: { x_mm: target.point.x_mm, y_mm: target.point.y_mm } }
      : {}),
    ...(rotation !== null && rotation !== underlay.rotation_deg ? { rotation_deg: rotation } : {}),
  };
  const apply = async () => {
    if (await editUnderlay(underlay.id, changes)) setBase(null);
  };
  const commitOpacity = () => {
    if (opacity !== underlay.opacity_percent)
      void setView(underlay.id, { opacity_percent: opacity });
  };

  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="font-mono text-xs">
        {underlay.file_name} · {underlay.target_label ?? "off the grid"} · {underlay.rotation_text}
      </p>
      <LayerList
        layers={underlay.layers}
        hidden={hidden}
        onChange={(names) =>
          void setView(underlay.id, {
            hidden_layers: underlay.layers.filter((l) => names.has(l.name)).map((l) => l.name),
          })
        }
      />
      {prepared && (
        <UnderlayPreview
          prepared={prepared}
          visible={visibleIndices(prepared, hidden)}
          base={base}
          onPick={setBase}
        />
      )}
      <p className="text-xs text-text-muted">
        {base === null
          ? "The base point stays; click the drawing to choose a new one."
          : "New base point chosen: apply to move the underlay."}
      </p>
      <PlacementFields
        intersections={intersections}
        targetIndex={targetIndex}
        onTarget={setTargetIndex}
        rotation={rotation}
        onRotation={setRotation}
      />
      <div className="flex gap-2">
        <Button disabled={Object.keys(changes).length === 0} onClick={() => void apply()}>
          Apply placement
        </Button>
        <Button variant="danger" onClick={() => void removeUnderlay(underlay.id)}>
          Remove underlay
        </Button>
      </div>
      <OpacitySlider value={opacity} onChange={setOpacity} onCommit={commitOpacity} />
    </div>
  );
}

function LayerList(props: {
  layers: Layer[];
  hidden: ReadonlySet<string>;
  onChange: (hidden: Set<string>) => void;
}) {
  return (
    <fieldset className="flex max-h-28 flex-col gap-1 overflow-auto">
      <legend className="mb-1 text-xs text-text-muted">Layers</legend>
      {props.layers.map((layer) => (
        <Checkbox
          key={layer.name}
          label={`${layer.name} (${layer.entity_count})`}
          checked={!props.hidden.has(layer.name)}
          onChange={(e) => {
            const next = new Set(props.hidden);
            if (e.target.checked) next.delete(layer.name);
            else next.add(layer.name);
            props.onChange(next);
          }}
        />
      ))}
    </fieldset>
  );
}

function PlacementFields(props: {
  intersections: Intersection[];
  targetIndex: number;
  onTarget: (index: number) => void;
  rotation: number | null;
  onRotation: (value: number | null) => void;
}) {
  return (
    <div className="flex flex-wrap gap-3">
      <div className="w-44">
        <Select
          label="On grid intersection"
          value={String(props.targetIndex)}
          options={[
            ...(props.targetIndex < 0 ? [{ value: "-1", label: "Off the grid" }] : []),
            ...props.intersections.map((i, index) => ({ value: String(index), label: i.label })),
          ]}
          onChange={(e) => props.onTarget(Number(e.target.value))}
        />
      </div>
      <div className="w-36">
        <NumberInput
          label="Rotation"
          unit="°"
          min={-180}
          max={180}
          value={props.rotation}
          onChange={props.onRotation}
        />
      </div>
    </div>
  );
}

/** 0-100 %; `onCommit` (edit mode, ribbon) fires when the user lets go, not on every step. */
export function OpacitySlider(props: {
  value: number;
  onChange: (value: number) => void;
  onCommit?: () => void;
  width?: string;
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-text-muted">
      Opacity
      <input
        type="range"
        min={0}
        max={100}
        step={1}
        value={props.value}
        onChange={(e) => props.onChange(Number(e.target.value))}
        onPointerUp={props.onCommit}
        onKeyUp={props.onCommit}
        onBlur={props.onCommit}
        className={`${props.width ?? "w-40"} accent-accent`}
      />
      <span className="font-mono tabular-nums text-text">{props.value} %</span>
    </label>
  );
}

function Notes({ lines }: { lines: (string | null | undefined)[] }) {
  const shown = lines.filter((l): l is string => Boolean(l));
  if (shown.length === 0) return null;
  return (
    <ul className="flex flex-col gap-1 text-xs text-text-muted">
      {shown.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

/** After an import: show a storey it went onto (the shown one if it is among them) and zoom
 * to the underlay and the grids, so the alignment can be checked (founder). */
function showImported(storeyIds: readonly string[]): void {
  const view = useGridsStoreysStore.getState().view;
  if (view === null) return;
  const editor = useEditorStore.getState();
  const shown = shownStoreyId(editor.currentStoreyId, view.storeys);
  const storeyId = shown !== null && storeyIds.includes(shown) ? shown : storeyIds[0];
  if (storeyId === undefined) return;
  if (storeyId !== shown) editor.setCurrentStorey(storeyId);
  const extent = view.underlays.find((u) => u.storey_id === storeyId)?.extent ?? null;
  const fit = unionExtent(extent, view.plan_extent);
  if (fit !== null) useCanvasStore.getState().zoomTo(fit);
}
