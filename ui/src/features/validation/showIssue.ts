// Clicking an issue (spec 12 step 2): show its storey on the plan, select what it names in
// the one selection store and zoom to the engine's box. A soil issue with no box (no
// foundation uses the soil) opens the Soils tab with the soil highlighted.
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import type { Issue } from "./validationStore";

export function showIssue(issue: Issue): void {
  useSelectionStore.getState().select(issue.select_keys);
  if (issue.extent === null) {
    if (issue.select_keys.some((k) => k.startsWith("soil:")))
      useLayoutStore.getState().setMainView("soils");
    return;
  }
  useLayoutStore.getState().setMainView("canvas");
  if (issue.storey_id !== null) useEditorStore.getState().setCurrentStorey(issue.storey_id);
  useCanvasStore.getState().zoomTo(issue.extent);
}
