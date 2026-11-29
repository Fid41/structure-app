// Camera requests for the 3D view (spec 13 step 1): presets and zoom to fit, from the
// view's buttons, the F key and the ribbon. Each request is new (n counts), so asking for
// the same preset twice moves the camera back to it.
import { create } from "zustand";

export type CameraRequest = "top" | "front" | "side" | "iso" | "fit";

interface View3dState {
  request: { kind: CameraRequest; n: number } | null;
  ask: (kind: CameraRequest) => void;
  reset: () => void;
}

export const useView3dStore = create<View3dState>()((set, get) => ({
  request: null,
  ask: (kind) => set({ request: { kind, n: (get().request?.n ?? 0) + 1 } }),
  reset: () => set({ request: null }),
}));
