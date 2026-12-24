// The contextual tab (spec 28): a member the user selects in the plan, the 3D view or the
// model explorer shows its tab (beam → Beams, column → Columns, slab → Slabs, wall → Walls,
// footing → Foundations), only when the current tab is Home or a member tab (founder) and
// never while a text field has focus. Other selections (results rows, the model check,
// undo) never call it.
import { isTyping } from "../canvas/usePanZoom";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useLayoutStore } from "../shell/layoutStore";
import { MEMBER_TABS, type RibbonTabId } from "../shell/tabs";

/** The member tab of an element in the model view, or null (not a member). */
export function memberTabOf(elementId: string): RibbonTabId | null {
  const view = useGridsStoreysStore.getState().view;
  if (view === null) return null;
  const has = (list: readonly { id: string }[]) => list.some((e) => e.id === elementId);
  if (has(view.columns)) return "columns";
  if (has(view.beams)) return "beams";
  if (has(view.slabs)) return "slabs";
  if (has(view.walls)) return "walls";
  if (has(view.foundations)) return "foundations";
  return null;
}

/** Called by the user's own selection of `elementId` (plan click, 3D pick, explorer). */
export function showMemberTab(elementId: string): void {
  if (isTyping(document.activeElement)) return;
  const layout = useLayoutStore.getState();
  if (layout.ribbonTab !== "home" && !MEMBER_TABS.includes(layout.ribbonTab)) return;
  const tab = memberTabOf(elementId);
  if (tab !== null) layout.setRibbonTab(tab);
}
