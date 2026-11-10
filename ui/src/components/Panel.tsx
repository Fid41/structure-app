import type { ReactNode } from "react";

export interface PanelProps {
  title: string;
  /** Optional controls on the right of the header (e.g. IconButtons). */
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function Panel({ title, actions, children, className = "" }: PanelProps) {
  return (
    <section
      aria-label={title}
      className={`flex flex-col rounded border border-border bg-surface text-text ${className}`}
    >
      <header className="flex h-9 items-center justify-between gap-2 border-b border-border px-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {actions && <div className="flex items-center gap-1">{actions}</div>}
      </header>
      <div className="p-3 text-sm">{children}</div>
    </section>
  );
}
