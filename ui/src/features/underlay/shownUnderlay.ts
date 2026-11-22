// The underlay of the shown storey (spec 11 step 3a) and its view settings from the plan:
// shown / hidden (U, explorer eye), opacity and layers. View settings, saved with the project
// and never in undo; sent through the ordered edit queue.
import type { components } from "../../api/generated/schema";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useUnderlayStore } from "./underlayStore";

export type PlanUnderlay = components["schemas"]["UnderlayOut"];

/** The underlay on `storeyId`, if any (one per storey). */
export function storeyUnderlay(
  view: ModelView | null,
  storeyId: string | null,
): PlanUnderlay | null {
  return view?.underlays.find((u) => u.storey_id === storeyId) ?? null;
}

/** The underlay of the storey shown on the plan. */
export function useShownUnderlay(): PlanUnderlay | null {
  const view = useGridsStoreysStore((s) => s.view);
  const current = useEditorStore((s) => s.currentStoreyId);
  return storeyUnderlay(view, view === null ? null : shownStoreyId(current, view.storeys));
}

export function setUnderlayVisible(underlayId: string, visible: boolean): Promise<boolean> {
  return useUnderlayStore.getState().setView(underlayId, { visible });
}

/** U: show or hide the shown storey's underlay (nothing without one). */
export function toggleShownUnderlay(): void {
  const view = useGridsStoreysStore.getState().view;
  if (view === null) return;
  const storeyId = shownStoreyId(useEditorStore.getState().currentStoreyId, view.storeys);
  const underlay = storeyUnderlay(view, storeyId);
  if (underlay !== null) void setUnderlayVisible(underlay.id, !underlay.visible);
}
