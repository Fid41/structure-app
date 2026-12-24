import type { ReactNode } from "react";

/** Wraps a form field. When a suggestion filled it, the field gets an accent ring and the
 * suggestion's message, until the user edits the field or re-submits. */
export function Suggested({ message, children }: { message?: string; children: ReactNode }) {
  if (message === undefined) return <div className="min-w-0">{children}</div>;
  return (
    <div
      data-suggested="true"
      className="min-w-0 rounded ring-2 ring-accent ring-offset-2 ring-offset-surface"
    >
      {children}
      <p className="mt-1 text-xs text-brand-text">
        <span className="font-semibold">Suggested:</span> {message} · submit to re-run
      </p>
    </div>
  );
}
