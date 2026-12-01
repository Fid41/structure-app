// What the active tool needs or just did, in the status bar (spec 10 step 4b). Unlike the
// cursor hint it stays while the cursor is off the plan. Foundation tool: off the lowest
// storey, without a soil, the Ctrl+A count, or the picked supports.
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { CHOOSE_SOIL_HINT, FOUNDATION_START_HINT, placeBlocker } from "./foundations";

export function ToolStatus() {
  const tool = useEditorStore((s) => s.tool);
  const notice = useEditorStore((s) => s.toolNotice);
  const supports = useEditorStore((s) => s.foundationSupports);
  const soilId = useEditorStore((s) => s.foundationOptions.soilId);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const view = useGridsStoreysStore((s) => s.view);
  if (tool !== "foundation" || view === null) return null;
  const shown = shownStoreyId(currentStoreyId, view.storeys);
  const blocker = placeBlocker(view, shown, soilId, supports);
  let text: string;
  if (blocker !== null && blocker !== CHOOSE_SOIL_HINT && blocker !== FOUNDATION_START_HINT)
    text = blocker; // off the lowest storey, or no soil at all
  else {
    text =
      notice ?? (supports.length > 0 ? `Selected: ${supports.join(", ")}` : FOUNDATION_START_HINT);
    if (blocker === CHOOSE_SOIL_HINT) text = `${text} · ${CHOOSE_SOIL_HINT}`;
  }
  return (
    <span role="status" aria-label="Tool status">
      {text}
    </span>
  );
}
