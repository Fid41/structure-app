import { useEffect } from "react";
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { cell, mono, StatusCell, useResultsKey } from "./tableParts";
import { useSlabsStore } from "./slabsStore";

const COLUMNS = [
  "Slab",
  "Storey",
  "Method",
  "Panel case / edges",
  "h (mm)",
  "lx × ly (m)",
  "Bottom bars (x)",
  "Bottom bars (y)",
  "Top bars",
  "Back span uplift",
  "Utilisation",
  "Status",
];

/** Results tab: the Slabs table (spec 19 step 3b-2), one row per designed slab with the
 * engine's texts (bars per metre width); a row click selects the slab everywhere. The
 * back-span uplift check has its own column and status (founder). CSV built by the engine. */
export function SlabsPage() {
  const name = useProjectStore((s) => s.opened?.project.settings.name);
  const key = useResultsKey();
  const load = useSlabsStore((s) => s.load);
  const table = useSlabsStore((s) => (s.key === key ? s.table : null));
  const exportCsv = useSlabsStore((s) => s.exportCsv);
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  useEffect(() => load(key), [load, key]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const save = async () => {
    const path = await exportCsv(`${name || "project"}-slabs.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section aria-label="Slabs" className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Slabs</h2>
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
        <p className="text-text-muted">No slab designed yet: run Design to fill the table.</p>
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
            {table.rows.map((r) => (
              <tr
                key={r.element_id}
                aria-selected={chosen.has(r.element_id)}
                onClick={() => select([selectionKey("element", r.element_id)])}
                className={`cursor-default hover:bg-bg ${chosen.has(r.element_id) ? "bg-selection" : ""}`}
              >
                <td className={mono}>{r.element_id}</td>
                <td className={cell}>{r.storey_name}</td>
                <td className={cell}>{r.method}</td>
                <td className={cell}>{r.edges_text}</td>
                <td className={mono}>{r.thickness_text}</td>
                <td className={mono}>{r.size_text}</td>
                <td className={mono}>{r.bottom_x}</td>
                <td className={mono}>{r.bottom_y}</td>
                <td className={mono}>{r.top}</td>
                <td className={mono}>
                  {r.uplift_text}
                  {r.uplift_status && (
                    <div className="font-sans text-xs">
                      {r.uplift_status === "fail" ? "✗ Uplift" : "✓ No uplift"}
                    </div>
                  )}
                </td>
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
