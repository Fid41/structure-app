import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";

export const LAYOUT_STORAGE_KEY = "ui.layout";

/** Calc panel width limits from spec 01 §2 (UI layout only, not engineering values). */
export const CALC_PANEL_MIN_WIDTH_PX = 280;
export const CALC_PANEL_MAX_WIDTH_PX = 640;
export const CALC_PANEL_DEFAULT_WIDTH_PX = 360;
/** Expanded sidebar width limits (UI layout only); the collapsed sidebar is icons only. */
export const SIDEBAR_MIN_WIDTH_PX = 200;
export const SIDEBAR_MAX_WIDTH_PX = 480;
export const SIDEBAR_DEFAULT_WIDTH_PX = 256;

/** What fills the main area: the canvas (the Start screen while no project is open), the
 * Quick Design beam form (spec 05 step 4), or the project setup form for the open project
 * or a new one (spec 08 step 3). */
export type MainView = "canvas" | "quickBeam" | "projectSetup" | "newProject" | "gridsStoreys";

export interface LayoutState {
  sidebarCollapsed: boolean;
  calcPanelOpen: boolean;
  calcPanelWidth_px: number;
  sidebarWidth_px: number;
  bottomDrawerOpen: boolean;
  mainView: MainView;
  /** Sidebar → Elements model tree shown (unit 3.5c). */
  modelTreeOpen: boolean;
  toggleSidebar: () => void;
  toggleCalcPanel: () => void;
  openCalcPanel: () => void;
  setMainView: (view: MainView) => void;
  setCalcPanelWidth: (width_px: number) => void;
  setSidebarWidth: (width_px: number) => void;
  setBottomDrawerOpen: (open: boolean) => void;
  setModelTreeOpen: (open: boolean) => void;
}

type LayoutValues = Pick<
  LayoutState,
  | "sidebarCollapsed"
  | "calcPanelOpen"
  | "calcPanelWidth_px"
  | "sidebarWidth_px"
  | "bottomDrawerOpen"
  | "mainView"
  | "modelTreeOpen"
>;

/** The part of the layout that survives a restart. */
type PersistedLayout = Pick<
  LayoutState,
  "sidebarCollapsed" | "calcPanelOpen" | "calcPanelWidth_px" | "sidebarWidth_px" | "modelTreeOpen"
>;

export const LAYOUT_DEFAULTS: LayoutValues = {
  sidebarCollapsed: false,
  calcPanelOpen: true,
  calcPanelWidth_px: CALC_PANEL_DEFAULT_WIDTH_PX,
  sidebarWidth_px: SIDEBAR_DEFAULT_WIDTH_PX,
  bottomDrawerOpen: false,
  mainView: "canvas",
  modelTreeOpen: false,
};

export function clampCalcPanelWidth(width_px: number): number {
  return Math.min(CALC_PANEL_MAX_WIDTH_PX, Math.max(CALC_PANEL_MIN_WIDTH_PX, Math.round(width_px)));
}

export function clampSidebarWidth(width_px: number): number {
  return Math.min(SIDEBAR_MAX_WIDTH_PX, Math.max(SIDEBAR_MIN_WIDTH_PX, Math.round(width_px)));
}

/** localStorage that never throws: blocked storage only loses the preference. */
const safeLocalStorage: StateStorage = {
  getItem: (name) => {
    try {
      return window.localStorage.getItem(name);
    } catch {
      return null;
    }
  },
  setItem: (name, value) => {
    try {
      window.localStorage.setItem(name, value);
    } catch {
      // Preference is not persisted; the in-memory layout still applies.
    }
  },
  removeItem: (name) => {
    try {
      window.localStorage.removeItem(name);
    } catch {
      // Nothing to clean up if storage is unavailable.
    }
  },
};

/** Keep only well-formed saved values; anything else falls back to the default. */
function readPersisted(saved: unknown): Partial<PersistedLayout> {
  if (typeof saved !== "object" || saved === null) return {};
  const { sidebarCollapsed, calcPanelOpen, calcPanelWidth_px, sidebarWidth_px, modelTreeOpen } =
    saved as Record<string, unknown>;
  const result: Partial<PersistedLayout> = {};
  if (typeof sidebarCollapsed === "boolean") result.sidebarCollapsed = sidebarCollapsed;
  if (typeof calcPanelOpen === "boolean") result.calcPanelOpen = calcPanelOpen;
  if (typeof modelTreeOpen === "boolean") result.modelTreeOpen = modelTreeOpen;
  if (typeof calcPanelWidth_px === "number" && Number.isFinite(calcPanelWidth_px)) {
    result.calcPanelWidth_px = clampCalcPanelWidth(calcPanelWidth_px);
  }
  if (typeof sidebarWidth_px === "number" && Number.isFinite(sidebarWidth_px)) {
    result.sidebarWidth_px = clampSidebarWidth(sidebarWidth_px);
  }
  return result;
}

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      ...LAYOUT_DEFAULTS,
      toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
      toggleCalcPanel: () => set((state) => ({ calcPanelOpen: !state.calcPanelOpen })),
      openCalcPanel: () => set({ calcPanelOpen: true }),
      setMainView: (view) => set({ mainView: view }),
      setCalcPanelWidth: (width_px) => set({ calcPanelWidth_px: clampCalcPanelWidth(width_px) }),
      setSidebarWidth: (width_px) => set({ sidebarWidth_px: clampSidebarWidth(width_px) }),
      setBottomDrawerOpen: (open) => set({ bottomDrawerOpen: open }),
      setModelTreeOpen: (open) => set({ modelTreeOpen: open }),
    }),
    {
      name: LAYOUT_STORAGE_KEY,
      version: 1,
      storage: createJSONStorage(() => safeLocalStorage),
      partialize: (state): PersistedLayout => ({
        sidebarCollapsed: state.sidebarCollapsed,
        calcPanelOpen: state.calcPanelOpen,
        calcPanelWidth_px: state.calcPanelWidth_px,
        sidebarWidth_px: state.sidebarWidth_px,
        modelTreeOpen: state.modelTreeOpen,
      }),
      merge: (saved, current) => ({ ...current, ...readPersisted(saved) }),
    },
  ),
);
