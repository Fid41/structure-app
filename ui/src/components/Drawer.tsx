import { X } from "lucide-react";
import type { ReactNode } from "react";
import { IconButton } from "./IconButton";

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  /** Which screen edge it docks to; the parent layout positions it. */
  side?: "bottom" | "right";
  actions?: ReactNode;
  children: ReactNode;
}

/**
 * Non-modal docked panel (e.g. the validation error list). It does not trap focus
 * or block the page, so the canvas stays usable while it is open.
 */
export function Drawer({ open, onClose, title, side = "bottom", actions, children }: DrawerProps) {
  if (!open) return null;
  const edge = side === "bottom" ? "border-t" : "border-l";
  return (
    <section
      aria-label={title}
      data-side={side}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
      className={`flex flex-col border-border bg-surface text-text ${edge}`}
    >
      <header className="flex h-9 items-center justify-between gap-2 border-b border-border px-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        <div className="flex items-center gap-1">
          {actions}
          <IconButton icon={X} label={`Close ${title}`} onClick={onClose} />
        </div>
      </header>
      <div className="relative min-h-0 flex-1 overflow-auto p-3 text-sm">{children}</div>
    </section>
  );
}
