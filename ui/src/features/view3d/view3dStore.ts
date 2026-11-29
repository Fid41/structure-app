// State of the 3D view (spec 13): camera requests (presets and zoom to fit, from the view's
// buttons, the F key and the ribbon; each request is new, so asking for the same preset twice
// moves the camera back to it) and, from step 2, the storey filter and the hidden element
// types (not saved). The colour mode is saved with the layout (layoutStore `colour3dChoice`; null = automatic).
import { create } from "zustand";
import type { PrismKind, StoreyFilter } from "./sceneGeometry";

export type CameraRequest = "top" | "front" | "side" | "iso" | "fit";

interface View3dState {
  request: { kind: CameraRequest; n: number } | null;
  ask: (kind: CameraRequest) => void;
  /** Storeys shown (null = all). */
  storeys: StoreyFilter | null;
  setStoreys: (filter: StoreyFilter | null) => void;
  hiddenKinds: PrismKind[];
  toggleKind: (kind: PrismKind) => void;
  reset: () => void;
}

export const useView3dStore = create<View3dState>()((set, get) => ({
  request: null,
  ask: (kind) => set({ request: { kind, n: (get().request?.n ?? 0) + 1 } }),
  storeys: null,
  setStoreys: (storeys) => set({ storeys }),
  hiddenKinds: [],
  toggleKind: (kind) =>
    set((state) => ({
      hiddenKinds: state.hiddenKinds.includes(kind)
        ? state.hiddenKinds.filter((k) => k !== kind)
        : [...state.hiddenKinds, kind],
    })),
  reset: () => set({ request: null, storeys: null, hiddenKinds: [] }),
}));
