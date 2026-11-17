import { Info, X } from "lucide-react";
import { IconButton } from "../../components/IconButton";
import { useProjectStore } from "./projectStore";

/** The engine's notice from the last open (crash recovery, backup fallback). Not an error,
 * so it stays here until dismissed instead of going to the Errors panel. */
export function NoticeBanner() {
  const notice = useProjectStore((s) => s.notice);
  const dismiss = useProjectStore((s) => s.dismissNotice);
  if (!notice) return null;
  return (
    <div
      role="status"
      aria-label="Notice"
      className="flex items-start gap-2 border-b border-border bg-surface px-3 py-2 text-sm text-text"
    >
      <Info size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-accent" />
      <p className="flex-1">{notice}</p>
      <IconButton icon={X} label="Dismiss notice" onClick={dismiss} />
    </div>
  );
}
