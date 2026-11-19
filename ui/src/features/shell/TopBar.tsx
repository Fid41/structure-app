import { Redo2, Undo2 } from "lucide-react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { useProjectStore } from "../project/projectStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { ThemeToggle } from "./ThemeToggle";

/** Project name, code badge, Close project, undo/redo and theme; the page tabs, storey picker
 * and model actions are in the tab bar below (ui-context.md §3). */
export function TopBar() {
  const opened = useProjectStore((s) => s.opened);
  const busy = useProjectStore((s) => s.busy);
  const closeProject = useProjectStore((s) => s.closeProject);

  return (
    <header className="flex items-center gap-3 border-b border-border bg-surface px-3 py-1.5 text-text">
      <h1 className="max-w-64 self-center truncate text-sm font-semibold">
        {opened ? opened.project.settings.name || "Untitled" : "No project open"}
      </h1>
      <span className="self-center rounded border border-border px-2 py-0.5 text-xs text-text-muted">
        {/* The engine's short code label, as on the calc sheet header. */}
        {opened ? opened.code_label : "No code"}
      </span>
      {opened && (
        <Button className="self-center" disabled={busy} onClick={() => void closeProject()}>
          Close project
        </Button>
      )}
      {opened && <UndoRedo />}
      <div className="ml-auto" />
      <div className="self-center border-l border-border pl-2">
        <ThemeToggle />
      </div>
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
