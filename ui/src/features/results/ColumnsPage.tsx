import { useEffect } from "react";
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useColumnsStore } from "./slabsStore";
import { cell, mono, StatusCell, useResultsKey } from "./tableParts";

const HEADINGS = [
  "Column",
  "Storey",
  "b×h (mm)",
  "Case",
  "N",
  "Mx · My",
  "Slender",
  "Bars",
  "Links",
  "Utilisation",
  "Status",
];

/** Results tab: the Columns table (spec 20 step 2d), one row per designed column per storey
 * with the engine's texts; a row click selects the column everywhere. CSV built by the
 * engine. */
export function ColumnsPage() {
  const name = useProjectStore((s) => s.opened?.project.settings.name);
  const key = useResultsKey();
  const load = useColumnsStore((s) => s.load);
  const table = useColumnsStore((s) => (s.key === key ? s.table : null));
  const exportCsv = useColumnsStore((s) => s.exportCsv);
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  useEffect(() => load(key), [load, key]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const save = async () => {
    const path = await exportCsv(`${name || "project"}-columns.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section aria-label="Columns" className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Columns</h2>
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
        <p className="text-text-muted">No column designed yet: run Design to fill the table.</p>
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
                key={`${r.element_id}:${r.storey_id}`}
                aria-selected={chosen.has(r.element_id)}
                onClick={() => select([selectionKey("element", r.element_id)])}
                className={`cursor-default hover:bg-bg ${chosen.has(r.element_id) ? "bg-selection" : ""}`}
              >
                <td className={mono}>{r.element_id}</td>
                <td className={cell}>{r.storey_name}</td>
                <td className={mono}>{r.size_text}</td>
                <td className={cell}>{r.case}</td>
                <td className={mono}>{r.n_text}</td>
                <td className={mono}>
                  {r.mx_text} · {r.my_text}
                </td>
                <td className={cell}>{r.slender ? "yes" : "no"}</td>
                <td className={mono}>{r.bars}</td>
                <td className={mono}>{r.links}</td>
                <td className={mono}>{r.utilisation_text}</td>
                <StatusCell status={r.status} outOfDate={r.out_of_date} />
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
