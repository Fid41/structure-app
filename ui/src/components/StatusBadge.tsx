import type { ElementStatus } from "./status";

interface StatusLook {
  glyph: string;
  label: string;
  className: string;
  /** Hatched strip on the left edge (override fail); the label keeps a solid background. */
  hatchEdge?: boolean;
}

// ui-context.md §2: status is never colour alone — always glyph + label + colour.
const LOOKS: Record<ElementStatus, StatusLook> = {
  pass: { glyph: "✓", label: "Pass", className: "border-status-pass text-status-pass" },
  fail: { glyph: "✗", label: "Fail", className: "border-status-fail text-status-fail" },
  out_of_date: {
    glyph: "⟳",
    label: "Out of date",
    className: "border-status-out-of-date text-status-out-of-date",
  },
  not_designed: {
    glyph: "–",
    label: "Not designed",
    className: "border-status-not-designed text-status-not-designed",
  },
  override_fail: {
    glyph: "✗",
    label: "Override fail",
    className: "border-status-fail bg-surface text-status-fail",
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
      <span aria-hidden="true">{look.glyph}</span>
      <span>{look.label}</span>
    </span>
  );
}
