// Properties of the selected elements (spec 10 step 2c-1). Values come from the engine's
// project; a field sends one set_property for every selected element, on Enter or when it
// loses focus (one undoable step). Where the selected elements differ the field shows "—"
// until a value is entered. Only fields every selected element has are shown. The engine
// checks every value (whole millimetres, storeys, flange); a refused value shows the saved
// one again and the engine's message goes to the Errors panel.
import { BeamChoices } from "./BeamChoices";
import { ColumnChoices } from "./ColumnChoices";
import { FoundationChoices } from "./FoundationChoices";
import { SlabEdges } from "./SlabEdges";
import { RotateCw, Trash2 } from "lucide-react";
import { ElementLoads } from "../loads/ElementLoads";
import { useState, type KeyboardEvent } from "react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { NumberInput } from "../../components/NumberInput";
import { Select } from "../../components/Select";
import { requestDelete, rotateSelectedColumns } from "../editor/useEditorShortcuts";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import type { components } from "../../api/generated/schema";

type Project = components["schemas"]["Project"];
type Element = Project["elements"][number];
type Flange = components["schemas"]["BeamFlange"];
type Bars = components["schemas"]["BeamBars"];
type Cantilever = components["schemas"]["SlabCantilever"];

/** Fields per kind, in panel order (the engine's editable fields, spec 10 steps 2c, 3b). */
const FIELDS: Record<string, readonly string[]> = {
  column: ["b_mm", "h_mm", "angle_deg", "storey_from", "storey_to", "boundary_side"],
  beam: ["b_mm", "h_mm", "flange", "bars", "link_legs"],
  slab: ["slab_type", "thickness_mm"],
  wall: ["thickness_mm", "is_core", "storey_from", "storey_to"],
  foundation: ["foundation_type", "soil_ref"],
};
const KIND_NAME: Record<string, string> = {
  column: "Column",
  beam: "Beam",
  slab: "Slab",
  wall: "Wall",
  foundation: "Foundation",
};
/** Foundation types; the engine checks they fit the supports (spec 10 step 4). */
const FOUNDATION_TYPES = [
  { value: "pad", label: "Pad (one column)" },
  { value: "strip", label: "Strip (under walls)" },
  { value: "combined", label: "Combined (two columns)" },
  { value: "strap", label: "Strap (boundary column, then interior column)" },
];
/** A column's site boundary, in its grid's plan axes (spec 22 step 2c): the side the boundary
 * is on; its foundation is designed flush there. */
const BOUNDARY_SIDES = [
  { value: "none", label: "Not at a site boundary" },
  { value: "+x", label: "Boundary on its +x side" },
  { value: "-x", label: "Boundary on its -x side" },
  { value: "+y", label: "Boundary on its +y side" },
  { value: "-y", label: "Boundary on its -y side" },
];
/** Slab types; the engine refuses one that does not fit the panel's shape (unit 3.7). */
const SLAB_TYPES = [
  { value: "two_way", label: "Two-way" },
  { value: "one_way", label: "One-way" },
  { value: "irregular", label: "Irregular (non-rectangular panel)" },
];
export const MIXED = "—";

/** "none" for no boundary; undefined (mixed selection) stays as it is. */
function boundaryValue(value: unknown): unknown {
  return value === null ? "none" : value;
}
const NO_STOREYS: readonly { id: string; name: string }[] = [];

/** A cantilever slab has no type to choose (one-way, spec 10 step 3c); its projection is
 * edited instead. */
const CANTILEVER_SLAB_FIELDS = ["thickness_mm", "cantilever"] as const;

function fieldsOf(e: Element): readonly string[] {
  if (e.kind === "slab" && e.cantilever) return CANTILEVER_SLAB_FIELDS;
  return FIELDS[e.kind] ?? [];
}

function shared(elements: readonly Element[]): string[] {
  const [first, ...rest] = elements.map(fieldsOf);
  return (first ?? []).filter((f) => rest.every((fields) => fields.includes(f)));
}

/** The one value all elements have for `field`, or undefined when they differ. */
function common(elements: readonly Element[], field: string): unknown {
  const values = elements.map((e) => JSON.stringify((e as Record<string, unknown>)[field] ?? null));
  return values.every((v) => v === values[0]) && values[0] !== undefined
    ? (JSON.parse(values[0]) as unknown)
    : undefined;
}

export function PropertiesPanel() {
  const selectedIds = useSelectionStore((s) => s.selectedIds);
  const project = useProjectStore((s) => s.opened?.project ?? null);
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? NO_STOREYS);
  const beamPlans = useGridsStoreysStore((s) => s.view?.beams);
  const slabPlans = useGridsStoreysStore((s) => s.view?.slabs);
  const soils = useGridsStoreysStore((s) => s.view?.soils);
  const command = useGridsStoreysStore((s) => s.command);
  const ids = selectedOfKind(selectedIds, "element");
  const elements = ids
    .map((id) => project?.elements.find((e) => e.id === id))
    .filter((e): e is Element => e !== undefined && e.kind in FIELDS);

  if (elements.length === 0) {
    return <p className="text-text-muted">Select an element to see its properties.</p>;
  }
  const kinds = [...new Set(elements.map((e) => e.kind))];
  const title = elements.length === 1 ? (elements[0]?.id ?? "") : `${elements.length} elements`;
  // "Beam (cantilever)" / "Slab (cantilever)" when every selected one is (the engine decides).
  const cantilevers = new Set(
    [...(beamPlans ?? []), ...(slabPlans ?? [])].filter((p) => p.is_cantilever).map((p) => p.id),
  );
  const allCantilevers = elements.every((e) => cantilevers.has(e.id));
  const kindName =
    kinds.length !== 1
      ? "Mixed"
      : `${KIND_NAME[kinds[0] ?? ""] ?? ""}${allCantilevers ? " (cantilever)" : ""}`;
  const fields = shared(elements);
  const set = (field: string, value: unknown) =>
    command({
      type: "set_property",
      ids: elements.map((e) => e.id),
      field,
      value: value as never,
    });
  const storeyOptions = [...storeys].reverse().map((s) => ({ value: s.id, label: s.name }));
  // The engine's slab issues (broken panel, type that no longer fits), as given.
  const issues = elements.flatMap((e) => {
    const issue = slabPlans?.find((s) => s.id === e.id)?.issue;
    return issue === undefined || issue === null ? [] : [issue];
  });

  return (
    <section aria-label="Properties" className="flex flex-col gap-3">
      <header>
        <h3 className="font-mono text-sm font-semibold">{title}</h3>
        <p className="text-xs text-text-muted">{kindName}</p>
      </header>
      {issues.map((issue) => (
        <p key={issue} role="note" className="text-xs text-status-fail-text">
          ✗ {issue}
        </p>
      ))}
      {fields.includes("foundation_type") && (
        <PropertyChoice
          label="Foundation type"
          value={common(elements, "foundation_type")}
          options={FOUNDATION_TYPES}
          onCommit={(v) => set("foundation_type", v)}
        />
      )}
      {fields.includes("soil_ref") && (
        <PropertyChoice
          label="Soil profile"
          value={common(elements, "soil_ref")}
          options={(soils ?? []).map((soil) => ({ value: soil.id, label: soil.name }))}
          onCommit={(v) => set("soil_ref", v)}
        />
      )}
      {elements.length === 1 && elements[0]?.kind === "foundation" && (
        <p className="text-xs text-text-muted">Supports: {elements[0].supports.join(", ")}</p>
      )}
      {elements.length === 1 &&
        elements[0]?.kind === "foundation" &&
        elements[0].foundation_type !== "strip" &&
        project && (
          <FoundationChoices
            foundation={elements[0]}
            barMark={barPrefix(project.settings)}
            onCommit={(field, v) => set(field, v)}
          />
        )}
      {fields.includes("boundary_side") && (
        <PropertyChoice
          label="Site boundary"
          value={boundaryValue(common(elements, "boundary_side"))}
          options={BOUNDARY_SIDES}
          onCommit={(v) => set("boundary_side", v === "none" ? null : v)}
        />
      )}
      {fields.includes("slab_type") && (
        <PropertyChoice
          label="Slab type"
          value={common(elements, "slab_type")}
          options={SLAB_TYPES}
          onCommit={(v) => set("slab_type", v)}
        />
      )}
      {fields.includes("thickness_mm") && (
        <PropertyNumber
          label="Thickness"
          unit="mm"
          value={common(elements, "thickness_mm")}
          onCommit={(v) => set("thickness_mm", v)}
        />
      )}
      {fields.includes("cantilever") && (
        <ProjectionField
          value={common(elements, "cantilever") as Cantilever | null | undefined}
          onCommit={(v) => set("cantilever", v)}
        />
      )}
      {fields.includes("is_core") && (
        <Checkbox
          label="Core (part of a lift or stair core)"
          checked={common(elements, "is_core") === true}
          onChange={(event) => void set("is_core", event.target.checked)}
        />
      )}
      {fields.includes("b_mm") && (
        <PropertyNumber
          label="b"
          unit="mm"
          value={common(elements, "b_mm")}
          onCommit={(v) => set("b_mm", v)}
        />
      )}
      {fields.includes("h_mm") && (
        <PropertyNumber
          label="h"
          unit="mm"
          value={common(elements, "h_mm")}
          onCommit={(v) => set("h_mm", v)}
        />
      )}
      {fields.includes("angle_deg") && (
        <div className="flex items-end gap-2">
          <PropertyNumber
            label="Rotation"
            unit="°"
            value={common(elements, "angle_deg")}
            onCommit={(v) => set("angle_deg", v)}
          />
          <Button onClick={rotateSelectedColumns}>
            <RotateCw size={14} aria-hidden="true" /> Rotate 90° (R)
          </Button>
        </div>
      )}
      {fields.includes("storey_from") && (
        <PropertyChoice
          label="From storey"
          value={common(elements, "storey_from")}
          options={storeyOptions}
          onCommit={(v) => set("storey_from", v)}
        />
      )}
      {fields.includes("storey_to") && (
        <PropertyChoice
          label="To storey"
          value={common(elements, "storey_to")}
          options={storeyOptions}
          onCommit={(v) => set("storey_to", v)}
        />
      )}
      {fields.includes("flange") && (
        <FlangeFields
          value={common(elements, "flange") as Flange | null | undefined}
          onCommit={(v) => set("flange", v)}
        />
      )}
      {fields.includes("bars") && (
        <BeamChoices
          bars={common(elements, "bars") as Bars | null | undefined}
          texts={
            common(elements, "bars") === undefined
              ? undefined
              : beamPlans?.find((p) => p.id === elements[0]?.id)?.bars_text
          }
          legs={common(elements, "link_legs") as number | null | undefined}
          onBars={(v) => set("bars", v)}
          onLegs={(v) => set("link_legs", v)}
        />
      )}
      {elements.length === 1 && elements[0]?.kind === "column" && project && (
        <ColumnChoices
          column={elements[0]}
          storeys={storeys}
          barMark={barPrefix(project.settings)}
          onBars={(v) => set("bars", v)}
          onLink={(v) => set("link_mm", v)}
        />
      )}
      {elements.length === 1 && elements[0]?.kind === "slab" && (
        <SlabEdgeFields
          slab={elements[0]}
          plans={slabPlans}
          onCommit={(v) => set("edge_overrides", v)}
        />
      )}
      <ElementLoads ids={elements.map((e) => e.id)} />
      <div className="border-t border-border pt-3">
        <Button variant="danger" onClick={() => void requestDelete()}>
          <Trash2 size={14} aria-hidden="true" /> Delete (Del)
        </Button>
      </div>
    </section>
  );
}

/** The letter of the project's bars: R for BS 8110 mild steel, else the bar mark. */
function barPrefix(settings: Project["settings"]): string {
  return settings.code === "BS8110" && settings.bs8110.fy_MPa < 460 ? "R" : settings.bar_mark;
}

function onEnter(commit: () => void) {
  return (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") commit();
  };
}

/** A number committed on Enter or blur; `value` undefined = the selection differs ("—"). */
function PropertyNumber({
  label,
  unit,
  value,
  onCommit,
}: {
  label: string;
  unit: string;
  value: unknown;
  onCommit: (value: number) => Promise<boolean>;
}) {
  const saved = typeof value === "number" ? value : null;
  const [entry, setEntry] = useState<number | null>(saved);
  const [shown, setShown] = useState(saved);
  const [valid, setValid] = useState(true);
  if (saved !== shown) {
    setShown(saved);
    setEntry(saved);
  }
  const commit = () => {
    if (valid && entry !== null && entry !== saved) {
      void onCommit(entry).then((ok) => !ok && setEntry(saved));
    }
  };
  return (
    <NumberInput
      label={label}
      unit={unit}
      value={entry}
      placeholder={saved === null ? MIXED : undefined}
      onChange={setEntry}
      onValidityChange={setValid}
      onBlur={commit}
      onKeyDown={onEnter(commit)}
    />
  );
}

/** A choice committed on change; "—" while the selection differs. */
function PropertyChoice({
  label,
  value,
  options,
  onCommit,
}: {
  label: string;
  value: unknown;
  options: { value: string; label: string }[];
  onCommit: (value: string) => Promise<boolean>;
}) {
  const current = typeof value === "string" ? value : "";
  const shown = current === "" ? [{ value: "", label: MIXED }, ...options] : options;
  return (
    <Select
      label={label}
      value={current}
      options={shown}
      onChange={(event) => {
        if (event.target.value !== "" && event.target.value !== current)
          void onCommit(event.target.value);
      }}
    />
  );
}

/** A cantilever slab's clear projection from the beam's outer face (mm, as stored); its side
 * is kept. Shown only when every selected cantilever slab is on the same side. */
function ProjectionField({
  value,
  onCommit,
}: {
  value: Cantilever | null | undefined;
  onCommit: (value: Cantilever) => Promise<boolean>;
}) {
  if (value === null || value === undefined) return null;
  return (
    <PropertyNumber
      label="Projection from the beam face"
      unit="mm"
      value={value.projection_mm}
      onCommit={(projection_mm) => onCommit({ projection_mm, side: value.side })}
    />
  );
}

/** Flange of a beam: nothing is sent until both bf and hf are entered (founder). */
function FlangeFields({
  value,
  onCommit,
}: {
  value: Flange | null | undefined;
  onCommit: (value: Flange | null) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(value !== null && value !== undefined);
  const [bf, setBf] = useState<number | null>(value?.bf_mm ?? null);
  const [hf, setHf] = useState<number | null>(value?.hf_mm ?? null);
  const [kind, setKind] = useState<Flange["flange_kind"]>(value?.flange_kind ?? "T");
  const [shown, setShown] = useState(value);
  if (JSON.stringify(value) !== JSON.stringify(shown)) {
    setShown(value);
    setOpen(value !== null && value !== undefined);
    setBf(value?.bf_mm ?? null);
    setHf(value?.hf_mm ?? null);
    setKind(value?.flange_kind ?? "T");
  }
  const send = (next: { bf: number | null; hf: number | null; kind: Flange["flange_kind"] }) => {
    if (next.bf === null || next.hf === null) return; // both needed
    const flange: Flange = { bf_mm: next.bf, hf_mm: next.hf, flange_kind: next.kind };
    if (JSON.stringify(flange) !== JSON.stringify(value)) void onCommit(flange);
  };
  return (
    <fieldset className="flex flex-col gap-2">
      <Checkbox
        label="Flanged (T or L beam)"
        checked={open}
        onChange={(event) => {
          setOpen(event.target.checked);
          if (!event.target.checked && value) void onCommit(null);
        }}
      />
      {open && (
        <>
          <NumberInput
            label="Flange width bf"
            unit="mm"
            value={bf}
            placeholder={value === undefined ? MIXED : undefined}
            onChange={setBf}
            onBlur={() => send({ bf, hf, kind })}
            onKeyDown={onEnter(() => send({ bf, hf, kind }))}
          />
          <NumberInput
            label="Flange depth hf"
            unit="mm"
            value={hf}
            placeholder={value === undefined ? MIXED : undefined}
            onChange={setHf}
            onBlur={() => send({ bf, hf, kind })}
            onKeyDown={onEnter(() => send({ bf, hf, kind }))}
          />
          <Select
            label="Flange shape"
            value={kind}
            options={[
              { value: "T", label: "T (both sides)" },
              { value: "L", label: "L (one side)" },
            ]}
            onChange={(event) => {
              const next = event.target.value === "L" ? "L" : "T";
              setKind(next);
              send({ bf, hf, kind: next });
            }}
          />
        </>
      )}
    </fieldset>
  );
}

type SlabPlan = components["schemas"]["SlabPlanOut"];

/** The edges of one slab in a rectangular panel, from the engine's plan view; none for a
 * cantilever, broken or irregular slab. */
function SlabEdgeFields({
  slab,
  plans,
  onCommit,
}: {
  slab: Element;
  plans: readonly SlabPlan[] | undefined;
  onCommit: (value: components["schemas"]["EdgeOverride"][]) => Promise<boolean>;
}) {
  const plan = plans?.find((p) => p.id === slab.id);
  if (slab.kind !== "slab" || !plan?.edges) return null;
  return (
    <SlabEdges
      edges={plan.edges}
      overrides={slab.edge_overrides}
      caseText={plan.panel_case_text}
      onCommit={onCommit}
    />
  );
}
