import { useProjectStore } from "./projectStore";
import { useSaveStatus, type SaveStatus } from "./useSaveStatus";

/** Local wall-clock time of a save, e.g. "12:04" (display formatting only). */
export function savedTimeText(savedAt: string): string {
  const time = new Date(savedAt);
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${pad(time.getHours())}:${pad(time.getMinutes())}`;
}

export function saveStatusLabel(status: SaveStatus | null): string {
  switch (status?.state) {
    case "pending":
    case "saving":
      return "⟳ Saving…";
    case "saved":
      return status.saved_at ? `Saved ✓ ${savedTimeText(status.saved_at)}` : "Saved ✓";
    case "error":
      return "✗ Autosave failed";
    default:
      return "– No project open";
  }
}

/** Status bar autosave item (spec 08 step 2): glyph + words, so it reads without colour. */
export function SaveStatusText() {
  const engineStatus = useSaveStatus();
  // Only while a project is open here: never "Saved ✓" on the Start screen (founder bug,
  // 2026-11-21); useSaveStatus resyncs if the engine still holds a project.
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const status = projectOpen ? engineStatus : null;
  const failed = status?.state === "error";
  return (
    <span
      role="status"
      aria-label="Autosave"
      data-state={status?.state ?? "unknown"}
      title={failed ? (status.message ?? undefined) : undefined}
      className={failed ? "text-status-fail-text" : undefined}
    >
      {saveStatusLabel(status)}
    </span>
  );
}
