import type { FormEvent, ReactNode } from "react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Input } from "../../components/Input";
import { NumberInput } from "../../components/NumberInput";
import { Select } from "../../components/Select";
import { useToast } from "../../components/toastContext";
import { useLayoutStore } from "../shell/layoutStore";
import { BeamGeometryFields } from "./BeamGeometryFields";
import {
  EDITIONS,
  EXPOSURES,
  exampleValues,
  type Edition,
  type Exposure,
  type NumberField,
  type QuickBeamFormValues,
} from "./formModel";
import { useQuickBeamStore } from "./quickBeamStore";
import { Suggested } from "./Suggested";

const EDITION_OPTIONS = EDITIONS.map((e) => ({ value: e, label: e }));
const EXPOSURE_OPTIONS = EXPOSURES.map((e) => ({ value: e, label: e.replace("_", " ") }));

/** "span1" → "Span 1", "supportB" → "Support B" (display only). */
export function locationLabel(location: string): string {
  const match = /^(span|support)(.+)$/.exec(location);
  if (!match) return location;
  return `${match[1] === "span" ? "Span" : "Support"} ${match[2]}`;
}

function Fieldset({ legend, children }: { legend: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2 rounded border border-border bg-surface p-3">
      <legend className="px-1 text-sm font-semibold">{legend}</legend>
      {children}
    </fieldset>
  );
}

const grid = "grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-3";
// Edition labels run to "1997 + Amd 3 (2007)"; the select never gets narrower than that.
const EDITION_SELECT_CLASS = "min-w-56 grow basis-56";

/** Quick Beam form (spec 05 step 4). Submit sends the inputs to the engine; the result opens
 * in the calc panel. Suggestions fill fields here; nothing re-runs until Submit. */
export function QuickBeamForm() {
  const toast = useToast();
  const { values, highlights, result, changedSinceResult, submitting, missing, error } =
    useQuickBeamStore();
  const edit = useQuickBeamStore((s) => s.edit);
  const load = useQuickBeamStore((s) => s.load);
  const submit = useQuickBeamStore((s) => s.submit);
  const openCalcPanel = useLayoutStore((s) => s.openCalcPanel);

  const set = (change: Partial<QuickBeamFormValues>, field?: string) =>
    edit({ ...values, ...change }, field);

  function number(field: NumberField, label: string, unit: string, min = 0) {
    return (
      <Suggested message={highlights[field]}>
        <NumberInput
          label={label}
          unit={unit}
          min={min}
          value={values[field]}
          onChange={(v) => set({ [field]: v }, field)}
        />
      </Suggested>
    );
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    await submit();
    const state = useQuickBeamStore.getState();
    if (state.error !== null) toast({ tone: "error", message: state.error });
    else if (state.missing.length === 0) openCalcPanel();
  }

  const designed = (result?.sections ?? [])
    .filter((s) => s.kind !== "shear")
    .map((s) => s.location);
  const barLocations = [...new Set([...designed, ...Object.keys(values.tension_bars)])];

  return (
    <section aria-label="Quick beam" className="min-h-0 flex-1 overflow-auto bg-bg p-4 text-text">
      <form
        onSubmit={(e) => void onSubmit(e)}
        noValidate
        className="mx-auto flex max-w-3xl min-w-0 flex-col gap-4"
      >
        <header className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">Quick Design: Beam (BS 8110)</h2>
          <Button onClick={() => load(exampleValues())}>Load example</Button>
        </header>

        <Fieldset legend="Beam">
          <div className="flex flex-wrap gap-3">
            <Input
              label="Element ID"
              className="grow basis-36"
              value={values.element_id}
              onChange={(e) => set({ element_id: e.target.value })}
            />
            <Select
              label="BS 8110 edition"
              className={EDITION_SELECT_CLASS}
              options={EDITION_OPTIONS}
              value={values.edition}
              onChange={(e) => set({ edition: e.target.value as Edition })}
            />
          </div>
          <BeamGeometryFields values={values} onChange={(v) => edit(v)} />
        </Fieldset>

        <Fieldset legend="Section">
          <div className={grid}>
            {number("b_mm", "b (web width)", "mm")}
            {number("h_mm", "h (overall depth)", "mm")}
          </div>
          <Checkbox
            label="Flanged (T or L)"
            checked={values.flanged}
            onChange={(e) => set({ flanged: e.target.checked })}
          />
          {values.flanged && (
            <div className={grid}>
              {number("bf_mm", "Flange width bf", "mm")}
              {number("hf_mm", "Flange depth hf", "mm")}
              <Select
                label="Flange type"
                options={[
                  { value: "T", label: "T" },
                  { value: "L", label: "L" },
                ]}
                value={values.flange_kind}
                onChange={(e) => set({ flange_kind: e.target.value === "L" ? "L" : "T" })}
              />
            </div>
          )}
        </Fieldset>

        <Fieldset legend="Materials and detailing">
          <div className={grid}>
            {number("fcu_MPa", "fcu", "N/mm²")}
            {number("fy_MPa", "fy", "N/mm²")}
            {number("fyv_MPa", "fyv (links)", "N/mm²")}
            {number("cover_mm", "Cover to links", "mm")}
            {number("link_diameter_mm", "Link diameter", "mm")}
            {number("link_legs", "Link legs", "", 2)}
            {number("aggregate_mm", "Aggregate size", "mm")}
            {number("main_bar_diameter_mm", "Assumed main bar", "mm")}
            {number("min_main_bar_mm", "Smallest main bar", "mm")}
            <Select
              label="Exposure"
              options={EXPOSURE_OPTIONS}
              value={values.exposure}
              onChange={(e) => set({ exposure: e.target.value as Exposure })}
            />
          </div>
        </Fieldset>

        <Fieldset legend="Self-weight">
          <Checkbox
            label="Add beam self-weight to the dead load"
            checked={values.include_self_weight}
            onChange={(e) => set({ include_self_weight: e.target.checked })}
          />
          {values.include_self_weight && (
            <div className={grid}>
              <NumberInput
                label="Unit weight (empty = code default)"
                unit="kN/m³"
                min={0}
                value={values.unit_weight_kN_per_m3}
                onChange={(v) => set({ unit_weight_kN_per_m3: v })}
              />
            </div>
          )}
        </Fieldset>

        <Fieldset legend="Tension bars">
          {barLocations.length === 0 ? (
            <p className="text-xs text-text-muted">
              Auto. Submit once to choose bars for each designed section.
            </p>
          ) : (
            <div className={grid}>
              {barLocations.map((location) => {
                const field = `tension_bars.${location}`;
                return (
                  <Suggested key={location} message={highlights[field]}>
                    <Input
                      label={`${locationLabel(location)} tension bars`}
                      placeholder="Auto"
                      value={values.tension_bars[location] ?? ""}
                      onChange={(e) =>
                        set(
                          { tension_bars: { ...values.tension_bars, [location]: e.target.value } },
                          field,
                        )
                      }
                    />
                  </Suggested>
                );
              })}
            </div>
          )}
          <p className="text-xs text-text-muted">Empty = Auto. Format e.g. 3Y20.</p>
        </Fieldset>

        {missing.length > 0 && (
          <p role="alert" className="text-sm text-status-fail">
            ✗ Fill in: {missing.join(", ")}
          </p>
        )}
        {error !== null && (
          <p role="alert" className="text-sm text-status-fail">
            ✗ Engine: {error}
          </p>
        )}
        {changedSinceResult && (
          <p role="status" className="border-l-4 border-status-out-of-date pl-2 text-sm">
            ⟳ Inputs changed since the last run. Submit to update the calc panel.
          </p>
        )}
        <div>
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? "Designing…" : "Submit"}
          </Button>
        </div>
      </form>
    </section>
  );
}
