import { useEffect } from "react";
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useFoundationsStore } from "./slabsStore";
import { cell, mono, StatusCell, useResultsKey } from "./tableParts";

const HEADINGS = [
  "Foundation",
  "Type",
  "Supports",
  "Soil",
  "Size (mm)",
  "Bars along x",
  "Bars along y",
  "Other bars",
  "Utilisation",
  "Status",
];

/** Results tab: the Foundations table (spec 22 step 1e), one row per designed pad
 * with the engine's texts; a row click selects the pad everywhere. CSV built by the
 * engine. */
export function FoundationsPage() {
  const name = useProjectStore((s) => s.opened?.project.settings.name);
  const key = useResultsKey();
  const load = useFoundationsStore((s) => s.load);
  const table = useFoundationsStore((s) => (s.key === key ? s.table : null));
  const exportCsv = useFoundationsStore((s) => s.exportCsv);
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  useEffect(() => load(key), [load, key]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const save = async () => {
    const path = await exportCsv(`${name || "project"}-foundations.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section
      aria-label="Foundations"
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Foundations</h2>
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
        <p className="text-text-muted">No pad designed yet: run Design to fill the table.</p>
      )}
      {table && table.rows.length > 0 && (
        <table className="w-max border-collapse text-sm">
          <thead className="text-left text-xs text-text-muted">
            <tr>
              {HEADINGS.map((c) => (
                <th key={c} className={cell}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r) => (
              <tr
                key={r.element_id}
                aria-selected={chosen.has(r.element_id)}
                onClick={() => select([selectionKey("element", r.element_id)])}
                className={`cursor-default hover:bg-bg ${chosen.has(r.element_id) ? "bg-selection" : ""}`}
              >
                <td className={mono}>{r.element_id}</td>
                <td>{r.kind}</td>
                <td className={mono}>{r.supports.join(", ")}</td>
                <td className={mono}>{r.soil_id}</td>
                <td className={mono}>{r.size_text}</td>
                <td className={mono}>{r.bars_x ?? "–"}</td>
                <td className={mono}>{r.bars_y ?? "–"}</td>
                <td className={mono}>{r.bars_more || "–"}</td>
                <td className={mono}>{r.utilisation_text ?? "–"}</td>
                <StatusCell status={r.status} outOfDate={r.out_of_date} />
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
