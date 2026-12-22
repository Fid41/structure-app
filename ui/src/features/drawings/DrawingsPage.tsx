import { useEffect } from "react";
import { useResultsKey } from "../results/tableParts";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { DrawingSheet } from "./DrawingSheet";
import { shownId, useDrawingsStore, type DrawingHead } from "./drawingsStore";

const KINDS: readonly (readonly [DrawingHead["kind"], string])[] = [
  ["beam", "Beams"],
  ["slab", "Slabs"],
  ["column", "Columns"],
  ["foundation", "Foundations"],
];

/** Drawings tab (spec 26 step 2, unit 6.4a-2): the member drawings the engine made from the
 * stored designs, one sheet at a time. A list row opens its drawing and selects its members
 * everywhere; rows naming a selected element are tinted. */
export function DrawingsPage() {
  const resultsKey = useResultsKey();
  const { list, openId, drawing, refused, label, load, open, pickLabel } = useDrawingsStore();
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  useEffect(() => load(resultsKey), [load, resultsKey]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const shown = shownId(list, openId);
  const head = list?.drawings.find((d) => d.id === shown);
  const picked = drawing?.views.flatMap((v) => v.items).find((i) => i.id === label);
  const pickedText = picked?.type === "text" ? picked.text : null;
  const keyed = drawing?.bar_key.find((k) => k.label === pickedText);

  return (
    <section aria-label="Member drawings" className="flex min-h-0 flex-1">
      <nav
        aria-label="Drawings"
        className="w-56 shrink-0 overflow-auto border-r border-border p-2 text-sm"
      >
        {list?.drawings.length === 0 && (
          <p className="text-text-muted">No drawings: run Design to make them.</p>
        )}
        {KINDS.map(([kind, heading]) => {
          const heads = list?.drawings.filter((d) => d.kind === kind) ?? [];
          if (heads.length === 0) return null;
          return (
            <div key={kind} className="mb-2">
              <h3 className="text-xs text-text-muted">{heading}</h3>
              <ul>
                {heads.map((d) => (
                  <li key={d.id}>
                    <button
                      type="button"
                      aria-current={d.id === shown ? "true" : undefined}
                      onClick={() => {
                        open(d.id);
                        select(d.members.map((m) => selectionKey("element", m)));
                      }}
                      className={`w-full rounded px-1 py-0.5 text-left ${
                        d.members.some((m) => chosen.has(m)) ? "bg-selection" : "hover:bg-bg"
                      } ${d.id === shown ? "border-l-2 border-accent font-semibold" : ""}`}
                    >
                      {d.title}
                      {d.reason !== "" && (
                        <span className="block text-xs">
                          <span aria-hidden="true" className="text-status-fail">
                            ✗{" "}
                          </span>
                          Not available
                        </span>
                      )}
                      {d.out_of_date && (
                        <span className="block text-xs">
                          <span aria-hidden="true" className="text-status-out-of-date">
                            ⟳{" "}
                          </span>
                          Out of date
                        </span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </nav>
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-2">
        <header className="flex flex-wrap items-baseline gap-2">
          <h2 className="text-base font-semibold">
            {drawing?.title_lines.join(" ") ?? head?.title ?? "Member drawings"}
          </h2>
          {list && (
            <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
              {list.code_label}
            </span>
          )}
        </header>
        {drawing?.out_of_date && (
          <p role="status" className="font-semibold text-status-fail">
            <span aria-hidden="true">✗ </span>OUT OF DATE: inputs changed since this design. Re-run
            Design before issuing.
          </p>
        )}
        {(drawing ?? head)?.provisional_marks && (
          <p className="font-semibold">
            PROVISIONAL MARKS: may change when all members are designed
          </p>
        )}
        {refused && (
          <p role="alert" className="border-l-4 border-status-fail pl-2">
            {head ? "Drawing not available" : "Drawings not available"}: {refused}
          </p>
        )}
        {drawing && !refused && <DrawingSheet drawing={drawing} label={label} onPick={pickLabel} />}
        {drawing && pickedText && (
          <p aria-label="Picked label" className="font-mono text-sm">
            {pickedText}
            {keyed && ` = ${keyed.full}`}
          </p>
        )}
        {drawing && (
          <div className="flex max-h-40 flex-wrap gap-6 overflow-auto text-xs">
            <ol aria-label="Notes" className="list-decimal pl-5">
              {drawing.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ol>
            {drawing.bar_key.length > 0 && (
              <dl aria-label="Bar key" className="grid grid-cols-2 gap-x-3 font-mono">
                {drawing.bar_key.map((k) => (
                  <div key={k.label} className="contents">
                    <dt>{k.label}</dt>
                    <dd>{k.full}</dd>
                  </div>
                ))}
              </dl>
            )}
            {drawing.warnings.map((w) => (
              <p key={w}>
                <span aria-hidden="true">⚠ </span>
                {w}
              </p>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
