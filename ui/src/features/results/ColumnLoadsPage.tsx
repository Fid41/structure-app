import { useEffect } from "react";
import { Button } from "../../components/Button";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useColumnLoadsStore, type ColumnLoads } from "./columnLoadsStore";

type Row = ColumnLoads["rows"][number];
type Value = Row["gk"];

const cell = "border-b border-border px-2 py-1 align-top";
const num = `${cell} text-right font-mono tabular-nums`;

/** Results tab: the Column loads table (spec 17 step 4). One row per column and wall base:
 * Gk, Qk, Qk,reduced and the ULS total per combination with its working, every number the
 * engine's text; walls also per metre. A row click selects the element everywhere. */
export function ColumnLoadsPage() {
  const opened = useProjectStore((s) => s.opened);
  const results = opened?.project.results ?? [];
  const key = [
    opened?.path ?? "",
    String(opened?.history.model_revision ?? ""),
    results.map((r) => `${r.element_id}:${r.status}:${r.input_hash}`).join(","),
  ].join("|");
  const load = useColumnLoadsStore((s) => s.load);
  const table = useColumnLoadsStore((s) => (s.key === key ? s.table : null));
  const exportCsv = useColumnLoadsStore((s) => s.exportCsv);
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  useEffect(() => load(key), [load, key]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const save = async () => {
    const path = await exportCsv(`${opened?.project.settings.name || "project"}-column-loads.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section
      aria-label="Column loads"
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Column loads</h2>
        {table && (
          <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
            {table.code_label}
          </span>
        )}
        {table && (
          <span className="text-xs text-text-muted">
            Imposed load reduction: {table.imposed_reduction ? "On" : "Off"}
          </span>
        )}
        <Button variant="secondary" className="ml-auto" onClick={() => void save()}>
          Export CSV
        </Button>
      </header>
      {table && (
        <p className="text-xs text-text-muted">{table.note}. Loads in kN; walls also kN/m.</p>
      )}
      {table && table.rows.length === 0 && (
        <p className="text-text-muted">No analysis yet: run Analyse to fill the table.</p>
      )}
      {table && table.rows.length > 0 && (
        <table className="w-max border-collapse text-sm">
          <thead className="text-left text-xs text-text-muted">
            <tr>
              <th className={cell}>Element</th>
              <th className={cell}>Storey</th>
              <th className={cell}>Status</th>
              <th className={`${cell} text-right`}>Gk</th>
              <th className={`${cell} text-right`}>Qk</th>
              <th className={`${cell} text-right`}>Qk,reduced</th>
              {table.combinations.map((c) => (
                <th key={c.name} className={`${cell} text-right`} title={c.clause}>
                  {c.name}
                  <div className="font-normal">{c.qk_used ? `uses ${c.qk_used}` : "dead only"}</div>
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
                <td className={`${cell} font-mono`}>
                  {r.element_id}
                  {r.length_text && (
                    <div className="text-xs text-text-muted">wall, {r.length_text} m</div>
                  )}
                </td>
                <td className={cell}>{r.storey_name}</td>
                <td className={cell}>
                  {r.out_of_date ? (
                    <>
                      <span aria-hidden="true" className="text-status-out-of-date">
                        ⟳{" "}
                      </span>
                      Out of date
                    </>
                  ) : (
                    "–"
                  )}
                </td>
                <ValueCell value={r.gk} />
                <ValueCell value={r.qk} />
                <ValueCell value={r.qk_reduced} />
                {r.uls.map((u) => (
                  <ValueCell key={u.combination} value={u.total} working={u.working} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function ValueCell({ value, working }: { value: Value; working?: string }) {
  return (
    <td className={num}>
      {value.text}
      {value.per_m_text && <div className="text-xs text-text-muted">{value.per_m_text} /m</div>}
      {working && <div className="text-xs font-normal text-text-muted">{working}</div>}
    </td>
  );
}
