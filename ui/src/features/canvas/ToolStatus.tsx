// What the active tool needs or just did, in the status bar (spec 10 step 4b). Unlike the
// cursor hint it stays while the cursor is off the plan. Foundation tool: off the lowest
// storey, without a soil, the Ctrl+A count, or the picked supports.
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { NO_SOIL_HINT, lowestStorey, lowestStoreyHint } from "./foundations";

export const FOUNDATION_START_HINT = "Click columns or walls, or Ctrl+A for the free columns";

export function ToolStatus() {
  const tool = useEditorStore((s) => s.tool);
  const notice = useEditorStore((s) => s.toolNotice);
  const supports = useEditorStore((s) => s.foundationSupports);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const view = useGridsStoreysStore((s) => s.view);
  if (tool !== "foundation" || view === null) return null;
  const lowest = lowestStorey(view);
  let text: string;
  if (lowest === null || shownStoreyId(currentStoreyId, view.storeys) !== lowest.id)
    text = lowestStoreyHint(lowest?.name ?? "");
  else if (view.soils.length === 0) text = NO_SOIL_HINT;
  else if (notice !== null) text = notice;
  else if (supports.length > 0) text = `Selected: ${supports.join(", ")}`;
  else text = FOUNDATION_START_HINT;
  return (
    <span role="status" aria-label="Tool status">
      {text}
    </span>
  );
}
