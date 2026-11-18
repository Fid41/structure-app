// Plan canvas view state (spec 09 step 3): the screen transform and the cursor position.
// UI state only, not saved; reset when the open project changes.
import { create } from "zustand";
import type { ViewTransform, WorldPoint } from "./transform";

interface CanvasState {
  /** null until the canvas has a size; it then fits the plan. */
  transform: ViewTransform | null;
  /** The view is a fit (not panned or zoomed since), so it follows the plan's extent. */
  fitted: boolean;
  /** Cursor in world mm while it is over the canvas. */
  cursor: WorldPoint | null;
  /** A pan or zoom by the user. */
  setTransform: (transform: ViewTransform) => void;
  /** A zoom to fit. */
  setFitted: (transform: ViewTransform) => void;
  setCursor: (cursor: WorldPoint | null) => void;
  reset: () => void;
}

export const useCanvasStore = create<CanvasState>()((set) => ({
  transform: null,
  fitted: true,
  cursor: null,
  setTransform: (transform) => set({ transform, fitted: false }),
  setFitted: (transform) => set({ transform, fitted: true }),
  setCursor: (cursor) => set({ cursor }),
  reset: () => set({ transform: null, fitted: true, cursor: null }),
}));
