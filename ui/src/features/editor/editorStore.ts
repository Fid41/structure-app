// Editor UI state that is not part of the model: the storey shown on the plan. Not saved.
import { create } from "zustand";

interface EditorState {
  /** The storey picked in the top bar; null = the lowest storey. */
  currentStoreyId: string | null;
  setCurrentStorey: (id: string) => void;
  reset: () => void;
}

export const useEditorStore = create<EditorState>()((set) => ({
  currentStoreyId: null,
  setCurrentStorey: (id) => set({ currentStoreyId: id }),
  reset: () => set({ currentStoreyId: null }),
}));

/** The storey to show: the picked one while it exists, else the lowest (stored first). */
export function shownStoreyId(
  currentStoreyId: string | null,
  storeys: readonly { id: string }[],
): string | null {
  if (currentStoreyId !== null && storeys.some((s) => s.id === currentStoreyId)) {
    return currentStoreyId;
  }
  return storeys[0]?.id ?? null;
}
