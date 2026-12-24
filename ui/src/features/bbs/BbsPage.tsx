import { useEffect, useState } from "react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { useToast } from "../../components/toastContext";
import { useProjectStore } from "../project/projectStore";
import { cell, mono, useResultsKey } from "../results/tableParts";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { BbsExportModal } from "./BbsExportModal";
import { MEMBER_TYPES, useBbsStore, type Filter, type MemberType } from "./bbsStore";

const LEFT_COLUMNS = new Set(["Member", "Bar mark", "Type & size", "Shape code"]);

/** Toggle `item` in a filter list; null means every item, and a full list becomes null. */
function toggled<T>(list: T[] | null, item: T, all: readonly T[]): T[] | null {
  const now = list ?? [...all];
  const next = now.includes(item) ? now.filter((x) => x !== item) : [...now, item];
  return next.length === all.length ? null : all.filter((x) => next.includes(x));
}

/** Reports tab: the bar bending schedule (spec 25 step 3b), printed as the engine gives it;
 * a row selects its members everywhere. The filter is for this session. */
export function BbsPage() {
  const project = useProjectStore((s) => s.opened?.project);
  const resultsKey = useResultsKey();
  const { filter, schedule, refused, load, setFilter, exportCsv } = useBbsStore();
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const toast = useToast();
  const [pdfOpen, setPdfOpen] = useState(false);
  useEffect(() => load(resultsKey), [load, resultsKey, filter]);

  const foundations = schedule?.foundations_key ?? "";
  const storeys: readonly (readonly [string, string])[] = [
    ...[...(project?.storeys ?? [])].reverse().map((s) => [s.id, s.name] as const),
    [foundations, "Foundations"],
  ];
  const storeyIds = storeys.map(([id]) => id);
  const types = MEMBER_TYPES.map(([t]) => t);
  const chosen = new Set(selectedOfKind(selected, "element"));
  const change = (next: Partial<Filter>) => setFilter({ ...filter, ...next });
  const name = project?.settings.name || "project";
  const save = async () => {
    const path = await exportCsv(`${name}-bbs.csv`);
    if (path) toast({ tone: "info", message: `Saved to ${path}` });
  };

  return (
    <section
      aria-label="Bar bending schedule"
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Bar bending schedule</h2>
        {schedule && (
          <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
            {schedule.code_label}
          </span>
        )}
        <Button
          variant="secondary"
          className="ml-auto"
          disabled={!schedule}
          onClick={() => void save()}
        >
          Export CSV
        </Button>
        <Button variant="secondary" disabled={!schedule} onClick={() => setPdfOpen(true)}>
          Export PDF
        </Button>
      </header>
      <div className="flex flex-wrap items-start gap-6 text-sm">
        <fieldset className="flex flex-wrap gap-3">
          <legend className="text-xs text-text-muted">Storeys</legend>
          {storeys.map(([id, label]) => (
            <Checkbox
              key={id || "foundations"}
              label={label}
              checked={filter.storeys === null || filter.storeys.includes(id)}
              onChange={() => change({ storeys: toggled(filter.storeys, id, storeyIds) })}
            />
          ))}
        </fieldset>
        <fieldset className="flex flex-wrap gap-3">
          <legend className="text-xs text-text-muted">Members</legend>
          {MEMBER_TYPES.map(([type, label]) => (
            <Checkbox
              key={type}
              label={label}
              checked={filter.types === null || filter.types.includes(type)}
              onChange={() => change({ types: toggled<MemberType>(filter.types, type, types) })}
            />
          ))}
        </fieldset>
        <Button variant="secondary" onClick={() => setFilter({ storeys: null, types: null })}>
          All
        </Button>
      </div>
      {schedule?.out_of_date && (
        <p role="status" className="font-semibold text-status-fail-text">
          <span aria-hidden="true">✗ </span>OUT OF DATE – NOT FOR CUTTING: re-run Design before
          issuing
        </p>
      )}
      {schedule?.partial && <p className="font-semibold">{schedule.partial}</p>}
      {refused && (
        <p role="alert" className="border-l-4 border-status-fail pl-2">
          Schedule not available: {refused}
        </p>
      )}
      {schedule && schedule.rows.length === 0 && (
        <p className="text-text-muted">No bars: run Design to fill the schedule.</p>
      )}
      {schedule && schedule.rows.length > 0 && (
        <table className="w-max border-collapse text-sm">
          <thead className="text-xs text-text-muted">
            <tr>
              {schedule.columns.map((c) => (
                <th
                  key={c}
                  className={`${cell} ${LEFT_COLUMNS.has(c) ? "text-left" : "text-right"}`}
                >
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {schedule.rows.map((r) => {
              const on = r.member_ids.some((id) => chosen.has(id));
              return (
                <tr
                  key={`${r.cells[0]}|${r.cells[1]}`}
                  aria-selected={on}
                  onClick={() => select(r.member_ids.map((id) => selectionKey("element", id)))}
                  className={`cursor-default hover:bg-bg ${on ? "bg-selection" : ""}`}
                >
                  {r.cells.map((text, k) => (
                    <td
                      key={schedule.columns[k]}
                      className={
                        LEFT_COLUMNS.has(schedule.columns[k] ?? "") ? cell : `${mono} text-right`
                      }
                    >
                      {text}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {schedule && schedule.rows.length > 0 && (
        <dl aria-label="Totals" className="grid w-max grid-cols-2 gap-x-6 text-sm">
          {schedule.totals.map((t) => (
            <div key={t.label} className="contents">
              <dt>{t.label}</dt>
              <dd className="font-mono tabular-nums">{t.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {schedule && <p className="max-w-4xl text-xs text-text-muted">{schedule.rounding_rule}</p>}
      {schedule?.warnings.map((w) => (
        <p key={w} className="text-xs">
          <span aria-hidden="true">⚠ </span>
          {w}
        </p>
      ))}
      <BbsExportModal open={pdfOpen} onOpenChange={setPdfOpen} fileName={`${name}-bbs.pdf`} />
    </section>
  );
}
