// A new element selection, from the canvas or the model explorer, opens the right dock on
// Properties, unless the user chose Calculations (spec 10 step 2c, founder).
import { useEffect } from "react";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";

export function useShowSelection(): void {
  useEffect(
    () =>
      useSelectionStore.subscribe((state, previous) => {
        const now = selectedOfKind(state.selectedIds, "element");
        const before = selectedOfKind(previous.selectedIds, "element");
        if (now.length > 0 && now.join() !== before.join()) {
          useLayoutStore.getState().showSelection();
        }
      }),
    [],
  );
}
