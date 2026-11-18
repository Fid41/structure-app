// Plan canvas view state (spec 09 step 3): the screen transform and the cursor position.
// UI state only, not saved; reset when the open project changes.
import { create } from "zustand";
import type { SnapResult } from "./snapping";
import type { Extent, ViewTransform, WorldPoint } from "./transform";

interface CanvasState {
  /** null until the canvas has a size; it then fits the plan. */
  transform: ViewTransform | null;
  /** The view is a fit (not panned or zoomed since), so it follows the plan's extent. */
  fitted: boolean;
  /** Cursor in world mm while it is over the canvas. */
  cursor: WorldPoint | null;
  /** Where the cursor snaps (spec 09 step 4); null when nothing is within tolerance. */
  snap: SnapResult | null;
  /** An extent to zoom to (model tree: zoom to a grid); the canvas applies it at its size. */
  zoomTarget: Extent | null;
  /** Why a placement click would do nothing here ("Snap to a grid point"), for the status bar. */
  hint: string | null;
  /** The engine panel under the cursor while the slab tool is active (its key). */
  hoverPanel: string | null;
  /** The beam a cantilever slab would hang off (slab tool, outside every panel). */
  hoverBeam: string | null;
  /** A pan or zoom by the user. */
  setTransform: (transform: ViewTransform) => void;
  /** A zoom to fit. */
  setFitted: (transform: ViewTransform) => void;
  setCursor: (cursor: WorldPoint | null) => void;
  setSnap: (snap: SnapResult | null) => void;
  setHint: (hint: string | null) => void;
  setHoverPanel: (key: string | null) => void;
  setHoverBeam: (id: string | null) => void;
  zoomTo: (extent: Extent) => void;
  clearZoomTarget: () => void;
  reset: () => void;
}

export const useCanvasStore = create<CanvasState>()((set) => ({
  transform: null,
  fitted: true,
  cursor: null,
  snap: null,
  zoomTarget: null,
  hint: null,
  hoverPanel: null,
  hoverBeam: null,
  setTransform: (transform) => set({ transform, fitted: false }),
  setFitted: (transform) => set({ transform, fitted: true }),
  setCursor: (cursor) => set({ cursor }),
  setSnap: (snap) => set({ snap }),
  setHint: (hint) => set({ hint }),
  setHoverPanel: (hoverPanel) => set({ hoverPanel }),
  setHoverBeam: (hoverBeam) => set({ hoverBeam }),
  zoomTo: (extent) => set({ zoomTarget: extent }),
  clearZoomTarget: () => set({ zoomTarget: null }),
  reset: () =>
    set({
      transform: null,
      fitted: true,
      cursor: null,
      snap: null,
      zoomTarget: null,
      hint: null,
      hoverPanel: null,
      hoverBeam: null,
    }),
}));
