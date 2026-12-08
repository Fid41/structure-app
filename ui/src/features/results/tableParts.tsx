import { ELEMENT_STATUSES, STATUS_TEXT, type ElementStatus } from "../../components/status";
import { useProjectStore } from "../project/projectStore";

// Shared by the results tables (Beams, Slabs).
export const cell = "border-b border-border px-2 py-1 align-top";
export const mono = `${cell} font-mono tabular-nums`;

function asStatus(value: string): ElementStatus {
  return ELEMENT_STATUSES.find((s) => s === value) ?? "not_designed";
}

/** Read a results table again when the project, its model revision or its results change. */
export function useResultsKey(): string {
  const opened = useProjectStore((s) => s.opened);
  const results = opened?.project.results ?? [];
  return [
    opened?.path ?? "",
    String(opened?.history.model_revision ?? ""),
    results.map((r) => `${r.element_id}:${r.status}:${r.input_hash}`).join(","),
  ].join("|");
}

/** A row's status: glyph + word, and "⟳ Out of date" under it when stale. */
export function StatusCell({ status, outOfDate }: { status: string; outOfDate: boolean }) {
  const text = STATUS_TEXT[asStatus(status)];
  return (
    <td className={cell}>
      <span aria-hidden="true">{text.glyph} </span>
      {text.label}
      {outOfDate && (
        <div className="text-xs">
          <span aria-hidden="true" className="text-status-out-of-date">
            ⟳{" "}
          </span>
          Out of date
        </div>
      )}
    </td>
  );
}
