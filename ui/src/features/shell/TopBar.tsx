import { Building2, Redo2, Settings, Undo2 } from "lucide-react";
import { IconButton } from "../../components/IconButton";
import { useProjectStore } from "../project/projectStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useTitleBarOverlay } from "./appWindow";
import { openSettings } from "./fileActions";
import { ThemeToggle } from "./ThemeToggle";

/** The title bar (unit 3.5g-1): on Windows and Linux the native one is hidden and this bar is
 * the window's drag region (`data-drag-region`: its buttons stay clickable, index.css); the
 * native minimise / maximise / close buttons are drawn over its right end, which is kept free
 * (titlebar-area env values). App mark, project name, code badge, undo/redo, theme. Close
 * project and the other file actions are in the File menu. */
export function TopBar() {
  useTitleBarOverlay();
  const opened = useProjectStore((s) => s.opened);

  return (
    <header
      data-drag-region
      className="flex h-10 shrink-0 items-center gap-3 border-b border-border bg-surface pl-3 text-text"
    >
      <Building2 size={18} aria-hidden="true" className="shrink-0 text-accent" />
      <h1 className="max-w-64 truncate text-sm font-semibold">
        {opened ? opened.project.settings.name || "Untitled" : "No project open"}
      </h1>
      <span className="rounded border border-border px-2 py-0.5 text-xs text-text-muted">
        {/* The engine's short code label, as on the calc sheet header. */}
        {opened ? opened.code_label : "No code"}
      </span>
      {opened && <UndoRedo />}
      <div className="ml-auto" />
      <IconButton icon={Settings} label="Settings (Ctrl+,)" onClick={openSettings} />
      <ThemeToggle />
    </header>
  );
}

/** Undo / redo of model edits; the labels are the engine's ("Undo Add column C1"). */
function UndoRedo() {
  const history = useProjectStore((s) => s.opened?.history ?? null);
  const undo = useGridsStoreysStore((s) => s.undo);
  const redo = useGridsStoreysStore((s) => s.redo);
  if (history === null) return null;
  const undoLabel = history.undo_label ? `Undo ${history.undo_label} (Ctrl+Z)` : "Nothing to undo";
  const redoLabel = history.redo_label ? `Redo ${history.redo_label} (Ctrl+Y)` : "Nothing to redo";
  return (
    <div className="flex items-center self-center" role="group" aria-label="Undo and redo">
      <IconButton
        icon={Undo2}
        label={undoLabel}
        disabled={!history.can_undo}
        onClick={() => void undo()}
      />
      <IconButton
        icon={Redo2}
        label={redoLabel}
        disabled={!history.can_redo}
        onClick={() => void redo()}
      />
    </div>
  );
}
