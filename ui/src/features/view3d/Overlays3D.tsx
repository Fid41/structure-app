// Overlays of the 3D view (spec 13 step 2): the legend, always visible, with the colour mode
// switch (status: swatch + glyph + word for every status, so status is never colour alone;
// type: swatch + name), and the filters: storeys shown (from … to, one storey when both are
// the same) and element-type toggles. Swatch colours are the same tokens the scene uses.
import { ELEMENT_STATUSES, STATUS_TEXT, type ElementStatus } from "../../components/status";
import { focusRing } from "../../components/styles";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { useLayoutStore } from "../shell/layoutStore";
import { effectiveColourMode, type ColourMode } from "./colours";
import { kindName } from "./pick";
import type { PrismKind } from "./sceneGeometry";
import { useView3dStore } from "./view3dStore";

export const KINDS: PrismKind[] = ["column", "beam", "slab", "wall", "foundation"];

const STATUS_SWATCH: Record<ElementStatus, string> = {
  pass: "bg-status-ok",
  fail: "bg-status-fail",
  out_of_date: "bg-status-warn",
  // Dashed outline as in the scene (spec 28): the grey is also the footings' type grey.
  not_designed: "bg-status-not-designed border border-dashed border-text-primary",
  override_fail: "bg-status-fail",
};
const TYPE_SWATCH: Record<PrismKind, string> = {
  column: "bg-member-column",
  beam: "bg-member-beam",
  slab: "bg-member-slab",
  wall: "bg-member-wall",
  foundation: "bg-member-foundation",
};
const MODES: { mode: ColourMode; label: string }[] = [
  { mode: "status", label: "Status" },
  { mode: "type", label: "Type" },
];
const toggle = (on: boolean) =>
  `rounded px-2 py-0.5 ${on ? "bg-selection text-text" : "text-text-muted hover:text-text"} ${focusRing}`;

export function Legend3D() {
  const view = useGridsStoreysStore((s) => s.view);
  const mode = effectiveColourMode(
    useLayoutStore((s) => s.colour3dChoice),
    view,
  );
  const setMode = useLayoutStore((s) => s.setColour3dChoice);
  return (
    <section
      aria-label="Legend"
      className="absolute bottom-3 right-3 rounded border border-border bg-surface p-2 text-xs"
    >
      <div role="group" aria-label="Colour by" className="mb-1 flex gap-1">
        {MODES.map((m) => (
          <button
            key={m.mode}
            type="button"
            aria-pressed={mode === m.mode}
            onClick={() => setMode(m.mode)}
            className={toggle(mode === m.mode)}
          >
            {m.label}
          </button>
        ))}
      </div>
      <ul className="space-y-0.5">
        {mode === "status"
          ? ELEMENT_STATUSES.map((s) => (
              <li key={s} className="flex items-center gap-1.5">
                <span aria-hidden="true" className={`size-3 rounded-sm ${STATUS_SWATCH[s]}`} />
                <span aria-hidden="true">{STATUS_TEXT[s].glyph}</span>
                <span>{STATUS_TEXT[s].label}</span>
              </li>
            ))
          : KINDS.map((k) => (
              <li key={k} className="flex items-center gap-1.5">
                <span aria-hidden="true" className={`size-3 rounded-sm ${TYPE_SWATCH[k]}`} />
                <span>{kindName(k)}</span>
              </li>
            ))}
      </ul>
    </section>
  );
}

export function Filters3D({ view }: { view: ModelView }) {
  const filter = useView3dStore((s) => s.storeys);
  const setStoreys = useView3dStore((s) => s.setStoreys);
  const hidden = useView3dStore((s) => s.hiddenKinds);
  const toggleKind = useView3dStore((s) => s.toggleKind);
  const lowest = view.storeys[0]?.id ?? "";
  const highest = view.storeys[view.storeys.length - 1]?.id ?? "";
  const from = filter?.from ?? lowest;
  const to = filter?.to ?? highest;
  const choose = (next: { from: string; to: string }) =>
    setStoreys(next.from === lowest && next.to === highest ? null : next);
  const topDown = [...view.storeys].reverse();
  const select = `rounded border border-border bg-surface px-1 py-0.5 ${focusRing}`;
  return (
    <div
      role="toolbar"
      aria-label="3D filters"
      className="absolute left-3 top-12 flex flex-col gap-1 rounded border border-border bg-surface p-2 text-xs"
    >
      <div className="flex items-center gap-1">
        <label className="flex items-center gap-1">
          Storeys from
          <select
            className={select}
            value={from}
            onChange={(e) => choose({ from: e.target.value, to })}
          >
            {topDown.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          to
          <select
            className={select}
            value={to}
            onChange={(e) => choose({ from, to: e.target.value })}
          >
            {topDown.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className={toggle(false)}
          disabled={filter === null}
          onClick={() => setStoreys(null)}
        >
          All
        </button>
      </div>
      <div role="group" aria-label="Element types" className="flex gap-1">
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            aria-pressed={!hidden.includes(k)}
            onClick={() => toggleKind(k)}
            className={toggle(!hidden.includes(k))}
          >
            {kindName(k)}s
          </button>
        ))}
      </div>
    </div>
  );
}
