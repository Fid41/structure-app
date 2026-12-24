import { STATUS_TEXT, type ElementStatus } from "./status";

interface StatusLook {
  className: string;
  /** Hatched strip on the left edge (override fail); the label keeps a solid background. */
  hatchEdge?: boolean;
}

// ui-context.md §2: status is never colour alone — always glyph + label + colour.
const LOOKS: Record<ElementStatus, StatusLook> = {
  pass: { className: "border-status-pass text-status-ok-text" },
  fail: { className: "border-status-fail text-status-fail-text" },
  out_of_date: {
    className: "border-status-out-of-date text-status-warn-text",
  },
  not_designed: {
    className: "border-status-not-designed text-status-not-designed",
  },
  override_fail: {
    className: "border-status-fail bg-surface text-status-fail-text",
    hatchEdge: true,
  },
};

export function StatusBadge({ status }: { status: ElementStatus }) {
  const look = LOOKS[status];
  return (
    <span
      data-status={status}
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs font-medium ${look.className}`}
    >
      {look.hatchEdge && (
        <span
          aria-hidden="true"
          className="hatch-status-fail -my-0.5 -ml-1.5 w-1.5 self-stretch rounded-l"
        />
      )}
      <span aria-hidden="true">{STATUS_TEXT[status].glyph}</span>
      <span>{STATUS_TEXT[status].label}</span>
    </span>
  );
}
