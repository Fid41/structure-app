// Editor keys (spec 10 step 2b; ui-context §5): C column, B beam, Esc cancel, Tab cantilever
// length after a beam start (step 2d), R rotate the
// selected columns 90°, Delete (asks first, step 2c-2), Ctrl+Z undo, Ctrl+Y / Ctrl+Shift+Z
// redo. Ignored while typing in a
// field (its own undo applies there). Shift+F (foundation) arrives in step 4.
import { useEffect } from "react";
import { isTyping } from "../canvas/usePanZoom";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useEditorStore } from "./editorStore";

/** Esc: drop a pending beam start, else go back to Select, else clear the selection. */
export function cancel(): void {
  const editor = useEditorStore.getState();
  if (editor.beamStart !== null) editor.setBeamStart(null);
  else if (editor.tool !== "select") editor.setTool("select");
  else useSelectionStore.getState().clear();
}

/** The selected columns, turned 90° (one undoable command). */
export function rotateSelectedColumns(): void {
  const view = useGridsStoreysStore.getState().view;
  const selected = selectedOfKind(useSelectionStore.getState().selectedIds, "element");
  const columns = new Set(view?.columns.map((c) => c.id) ?? []);
  const ids = selected.filter((id) => columns.has(id));
  if (ids.length > 0) void useGridsStoreysStore.getState().command({ type: "rotate_columns", ids });
}

/** Delete the selected elements: the engine's dry run first, then a confirmation
 * listing what goes with them (founder). Nothing changes until the user confirms. */
export async function requestDelete(): Promise<void> {
  const ids = selectedOfKind(useSelectionStore.getState().selectedIds, "element");
  if (ids.length === 0) return;
  const preview = await useGridsStoreysStore.getState().previewDelete(ids);
  if (preview !== null) useEditorStore.getState().setPendingDelete(preview);
}

/** Tool keys, while the plan is shown. */
export function useToolShortcuts(): void {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      if (isTyping(event.target) || event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.shiftKey) return; // Shift+F is the foundation tool (step 4)
      const key = event.key.toLowerCase();
      const editor = useEditorStore.getState();
      if (key === "c") editor.setTool("column");
      else if (key === "b") editor.setTool("beam");
      else if (key === "r") rotateSelectedColumns();
      else if (event.key === "Delete") void requestDelete();
      else if (event.key === "Escape") cancel();
      else if (event.key === "Tab" && editor.tool === "beam" && editor.beamStart !== null)
        editor.setLengthEntry(true); // free (cantilever) end, spec 10 step 2d
      else return;
      event.preventDefault();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}

/** Ctrl+Z / Ctrl+Y anywhere in the app while a project is open (not inside a field). */
export function useUndoShortcuts(): void {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      if (!event.ctrlKey || event.altKey || event.metaKey || isTyping(event.target)) return;
      const history = useProjectStore.getState().opened?.history;
      if (history === undefined) return;
      const key = event.key.toLowerCase();
      const store = useGridsStoreysStore.getState();
      if (key === "z" && !event.shiftKey) {
        event.preventDefault();
        if (history.can_undo) void store.undo();
      } else if (key === "y" || (key === "z" && event.shiftKey)) {
        event.preventDefault();
        if (history.can_redo) void store.redo();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
