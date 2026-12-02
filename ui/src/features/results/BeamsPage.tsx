import { useEffect } from "react";
import { Button } from "../../components/Button";
import { ELEMENT_STATUSES, STATUS_TEXT, type ElementStatus } from "../../components/status";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { create } from "zustand";
import { useBeamsStore } from "./beamsStore";
import { ColumnLoadsPage } from "./ColumnLoadsPage";

const cell = "border-b border-border px-2 py-1 align-top";
const mono = `${cell} font-mono tabular-nums`;
const COLUMNS = [
  "Beam",
  "Line",
  "Storey",
  "Span (m)",
  "b×h (mm)",
  "Bottom bars",
  "Top bars (start)",
  "Top bars (end)",
  "Links",
  "Utilisation",
  "Status",
];

function asStatus(value: string): ElementStatus {
  return ELEMENT_STATUSES.find((s) => s === value) ?? "not_designed";
}

/** Results tab: the Beams table (spec 18 step 2b-2), one row per designed beam with the
 * engine's texts; a row click selects the beam everywhere. CSV built by the engine. */
export function BeamsPage() {
  const opened = useProjectStore((s) => s.opened);
  const results = opened?.project.results ?? [];
  const key = [
    opened?.path ?? "",
    String(opened?.history.model_revision ?? ""),
    results.map((r) => `${r.element_id}:${r.status}:${r.input_hash}`).join(","),
  ].join("|");
  const load = useBeamsStore((s) => s.load);
  const table = useBeamsStore((s) => (s.key === key ? s.table : null));
  const exportCsv = useBeamsStore((s) => s.exportCsv);
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  useEffect(() => load(key), [load, key]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const save = async () => {
    const path = await exportCsv(`${opened?.project.settings.name || "project"}-beams.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section aria-label="Beams" className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Beams</h2>
        {table && (
          <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
            {table.code_label}
          </span>
        )}
        <Button variant="secondary" className="ml-auto" onClick={() => void save()}>
          Export CSV
        </Button>
      </header>
      {table && table.rows.length === 0 && (
        <p className="text-text-muted">No beam designed yet: run Design to fill the table.</p>
      )}
      {table && table.rows.length > 0 && (
        <table className="w-max border-collapse text-sm">
          <thead className="text-left text-xs text-text-muted">
            <tr>
              {COLUMNS.map((c) => (
                <th key={c} className={cell}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r) => {
              const status = STATUS_TEXT[asStatus(r.status)];
              return (
                <tr
                  key={r.element_id}
                  aria-selected={chosen.has(r.element_id)}
                  onClick={() => select([selectionKey("element", r.element_id)])}
                  className={`cursor-default hover:bg-bg ${chosen.has(r.element_id) ? "bg-selection" : ""}`}
                >
                  <td className={mono}>{r.element_id}</td>
                  <td className={mono}>{r.line}</td>
                  <td className={cell}>{r.storey_name}</td>
                  <td className={mono}>{r.span_text}</td>
                  <td className={mono}>{r.size_text}</td>
                  <td className={mono}>{r.bottom}</td>
                  <td className={mono}>{r.top_start}</td>
                  <td className={mono}>{r.top_end}</td>
                  <td className={mono}>{r.links}</td>
                  <td className={mono}>{r.utilisation_text}</td>
                  <td className={cell}>
                    <span aria-hidden="true">{status.glyph} </span>
                    {status.label}
                    {r.out_of_date && (
                      <div className="text-xs">
                        <span aria-hidden="true" className="text-status-out-of-date">
                          ⟳{" "}
                        </span>
                        Out of date
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

type ResultsView = "columns" | "beams";

/** Which Results table is shown (session only). */
export const useResultsView = create<{
  view: ResultsView;
  setView: (view: ResultsView) => void;
}>((set) => ({ view: "columns", setView: (view) => set({ view }) }));

/** Results tab: Column loads | Beams (spec 18 step 2b-2). */
export function ResultsPage() {
  const view = useResultsView((s) => s.view);
  const setView = useResultsView((s) => s.setView);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div role="group" aria-label="Results table" className="flex gap-1 px-4 pt-3">
        {(
          [
            ["columns", "Column loads"],
            ["beams", "Beams"],
          ] as const
        ).map(([value, label]) => (
          <Button
            key={value}
            variant={view === value ? "primary" : "secondary"}
            aria-pressed={view === value}
            onClick={() => setView(value)}
          >
            {label}
          </Button>
        ))}
      </div>
      {view === "beams" ? <BeamsPage /> : <ColumnLoadsPage />}
    </div>
  );
}
