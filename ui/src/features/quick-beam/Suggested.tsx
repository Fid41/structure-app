import type { ReactNode } from "react";

/** Wraps a form field. When a suggestion filled it, the field gets an accent ring and the
 * suggestion's message, until the user edits the field or re-submits. */
export function Suggested({ message, children }: { message?: string; children: ReactNode }) {
  if (message === undefined) return <div>{children}</div>;
  return (
    <div
      data-suggested="true"
      className="rounded ring-2 ring-accent ring-offset-2 ring-offset-surface"
    >
      {children}
      <p className="mt-1 text-xs text-accent">
        <span className="font-semibold">Suggested:</span> {message} · submit to re-run
      </p>
    </div>
  );
}
