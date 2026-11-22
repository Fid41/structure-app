// The one selection of the app (unit 3.5c; ui-context.md §5: selecting anywhere selects
// everywhere). Keys are kind-qualified, because ids are unique only within a kind (storey
// S1 and slab S1 can both exist): "grid:G1", "gridline:G1:B", "storey:S1", "element:B3",
// "soil:SP1", "underlay:U1".
// The model tree and the canvas use it now; the error list, results table and 3D view later.
import { create } from "zustand";

export type SelectionKind = "grid" | "gridline" | "storey" | "element" | "soil" | "underlay";

export function selectionKey(kind: SelectionKind, id: string): string {
  return `${kind}:${id}`;
}

/** The ids of one kind among the selected keys, in selection order. */
export function selectedOfKind(selectedIds: readonly string[], kind: SelectionKind): string[] {
  const prefix = `${kind}:`;
  return selectedIds.filter((key) => key.startsWith(prefix)).map((key) => key.slice(prefix.length));
}

interface SelectionState {
  selectedIds: string[];
  /** Replace the selection. */
  select: (keys: string[]) => void;
  clear: () => void;
}

export const useSelectionStore = create<SelectionState>()((set) => ({
  selectedIds: [],
  select: (keys) => set({ selectedIds: [...keys] }),
  clear: () => set({ selectedIds: [] }),
}));
