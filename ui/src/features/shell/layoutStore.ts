import { create } from "zustand";
import type { ColourMode } from "../view3d/colours";
import type { RibbonTabId } from "./tabs";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";

export const LAYOUT_STORAGE_KEY = "ui.layout";

/** Calc panel width limits from spec 01 §2 (UI layout only, not engineering values). */
export const CALC_PANEL_MIN_WIDTH_PX = 280;
export const CALC_PANEL_MAX_WIDTH_PX = 640;
export const CALC_PANEL_DEFAULT_WIDTH_PX = 360;
/** Expanded sidebar width limits (UI layout only); the collapsed sidebar is a thin rail. */
export const SIDEBAR_MIN_WIDTH_PX = 200;
export const SIDEBAR_MAX_WIDTH_PX = 480;
export const SIDEBAR_DEFAULT_WIDTH_PX = 256;

/** The Elements tab's view (spec 13): the 2D plan, the 3D view, or both side by side. */
export type PlanView = "2d" | "3d" | "split";
/** In Split, the pane last used (F and Zoom to fit act on it; not saved). */
export type PlanPane = "2d" | "3d";

/** Split view: the 2D pane's share of the width (UI layout only, spec 13 step 3). */
export const SPLIT_DEFAULT_RATIO = 0.5;
export const SPLIT_MIN_RATIO = 0.1;
export const SPLIT_MAX_RATIO = 0.9;
/** Neither pane of the split gets narrower than this (founder). */
export const SPLIT_MIN_PANE_PX = 320;

/** Loads shown on the plan (spec 14 step 2c): all, or one load type. */
export type LoadFilter = "all" | "dead" | "superimposed_dead" | "imposed" | "roof_imposed";
export const LOAD_FILTERS: readonly LoadFilter[] = [
  "all",
  "dead",
  "superimposed_dead",
  "imposed",
  "roof_imposed",
];

/** The bottom drawer's tabs (spec 12 step 2). */
export type DrawerTab = "check" | "messages";

/** What fills the main area: the canvas (the Start screen while no project is open), the
 * Quick Design beam form (spec 05 step 4), the project setup form for the open project or a
 * new one (spec 08 step 3), or a tab's page. Loads, Results, Drawings and Reports show the
 * canvas until their specs give them a page. */
export type MainView =
  | "canvas"
  | "quickBeam"
  | "projectSetup"
  | "newProject"
  | "grids"
  | "storeys"
  | "soils"
  | "loads"
  | "results"
  | "drawings"
  | "reports";

/** The right dock's tab (spec 10 step 2c). */
/** The right dock's tab; "drawing" only while the Drawings page is shown (never saved). */
export type DockTab = "properties" | "calc" | "drawing";

export interface LayoutState {
  sidebarCollapsed: boolean;
  calcPanelOpen: boolean;
  calcPanelWidth_px: number;
  sidebarWidth_px: number;
  bottomDrawerOpen: boolean;
  /** The bottom drawer's tab: the model check or the app's messages (spec 12 step 2). */
  drawerTab: DrawerTab;
  /** 2D plan, 3D view or Split in the Elements tab (spec 13; not saved). */
  planView: PlanView;
  activePane: PlanPane;
  /** Split view: the 2D pane's share of the width; remembered. */
  splitRatio: number;
  /** Loads tab plan: which loads are drawn (per computer). */
  loadFilter: LoadFilter;
  mainView: MainView;
  /** The ribbon tab shown (spec 28; session only). */
  ribbonTab: RibbonTabId;
  dockTab: DockTab;
  /** The user picked Calculations: a new selection keeps it (founder, spec 10 step 2c). */
  calcChosen: boolean;
  /** Section sizes printed on the plan ("230×450"), toolbar toggle. */
  showSizes: boolean;
  /** The ribbon is hidden (double-click a tab, unit 3.5g-2); remembered. */
  ribbonMinimised: boolean;
  /** Snap to underlay points (spec 11 step 3b); per computer, ribbon toggle. */
  underlaySnap: boolean;
  /** 3D view colours chosen by the user (spec 13 step 2); null = automatic (step 3:
   * Status once anything is designed, else Type); remembered. */
  colour3dChoice: ColourMode | null;
  toggleSidebar: () => void;
  toggleCalcPanel: () => void;
  openCalcPanel: () => void;
  setMainView: (view: MainView) => void;
  setRibbonTab: (tab: RibbonTabId) => void;
  setCalcPanelWidth: (width_px: number) => void;
  setSidebarWidth: (width_px: number) => void;
  setBottomDrawerOpen: (open: boolean) => void;
  /** Open the bottom drawer on a tab. */
  openDrawer: (tab: DrawerTab) => void;
  setDrawerTab: (tab: DrawerTab) => void;
  setPlanView: (view: PlanView) => void;
  setActivePane: (pane: PlanPane) => void;
  setSplitRatio: (ratio: number) => void;
  setLoadFilter: (filter: LoadFilter) => void;
  /** A tab clicked by the user. */
  chooseDockTab: (tab: DockTab) => void;
  /** Elements were selected: open the dock and show Properties unless Calculations was chosen
   * (the Drawing tab stays while it is shown). */
  showSelection: () => void;
  /** The Drawings page opened: the dock opens on its Drawing tab. */
  openDrawingTab: () => void;
  /** The Drawings page closed: back to the tab the user would see. */
  leaveDrawingTab: () => void;
  setShowSizes: (show: boolean) => void;
  toggleRibbon: () => void;
  setUnderlaySnap: (on: boolean) => void;
  setColour3dChoice: (mode: ColourMode) => void;
}

type LayoutValues = Pick<
  LayoutState,
  | "sidebarCollapsed"
  | "calcPanelOpen"
  | "calcPanelWidth_px"
  | "sidebarWidth_px"
  | "bottomDrawerOpen"
  | "drawerTab"
  | "planView"
  | "activePane"
  | "splitRatio"
  | "loadFilter"
  | "mainView"
  | "ribbonTab"
  | "dockTab"
  | "calcChosen"
  | "showSizes"
  | "ribbonMinimised"
  | "underlaySnap"
  | "colour3dChoice"
>;

/** The part of the layout that survives a restart. */
type PersistedLayout = Pick<
  LayoutState,
  | "sidebarCollapsed"
  | "calcPanelOpen"
  | "calcPanelWidth_px"
  | "sidebarWidth_px"
  | "dockTab"
  | "calcChosen"
  | "showSizes"
  | "ribbonMinimised"
  | "underlaySnap"
  | "colour3dChoice"
  | "splitRatio"
  | "loadFilter"
>;

export const LAYOUT_DEFAULTS: LayoutValues = {
  sidebarCollapsed: false,
  calcPanelOpen: true,
  calcPanelWidth_px: CALC_PANEL_DEFAULT_WIDTH_PX,
  sidebarWidth_px: SIDEBAR_DEFAULT_WIDTH_PX,
  bottomDrawerOpen: false,
  drawerTab: "check",
  planView: "2d",
  activePane: "2d",
  splitRatio: SPLIT_DEFAULT_RATIO,
  loadFilter: "all",
  mainView: "canvas",
  ribbonTab: "home",
  dockTab: "properties",
  calcChosen: false,
  showSizes: true,
  ribbonMinimised: false,
  underlaySnap: true,
  colour3dChoice: null,
};

export function clampCalcPanelWidth(width_px: number): number {
  return Math.min(CALC_PANEL_MAX_WIDTH_PX, Math.max(CALC_PANEL_MIN_WIDTH_PX, Math.round(width_px)));
}

export function clampSplitRatio(ratio: number): number {
  return Math.min(SPLIT_MAX_RATIO, Math.max(SPLIT_MIN_RATIO, ratio));
}

/** F and Zoom to fit act on the shown view, or in Split on the pane last used. */
export function fitsPane(pane: PlanPane): boolean {
  const { planView, activePane } = useLayoutStore.getState();
  return planView === "split" ? activePane === pane : planView === pane;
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
  const {
    sidebarCollapsed,
    calcPanelOpen,
    calcPanelWidth_px,
    sidebarWidth_px,
    dockTab,
    calcChosen,
    showSizes,
    ribbonMinimised,
    underlaySnap,
    colour3dChoice,
    splitRatio,
    loadFilter,
  } = saved as Record<string, unknown>;
  const result: Partial<PersistedLayout> = {};
  if (dockTab === "properties" || dockTab === "calc") result.dockTab = dockTab;
  if (typeof calcChosen === "boolean") result.calcChosen = calcChosen;
  if (typeof showSizes === "boolean") result.showSizes = showSizes;
  if (typeof ribbonMinimised === "boolean") result.ribbonMinimised = ribbonMinimised;
  if (typeof underlaySnap === "boolean") result.underlaySnap = underlaySnap;
  // The step 2 key `colour3d` is ignored: it was saved even when nobody chose (founder).
  if (colour3dChoice === "status" || colour3dChoice === "type")
    result.colour3dChoice = colour3dChoice;
  if (LOAD_FILTERS.includes(loadFilter as LoadFilter)) result.loadFilter = loadFilter as LoadFilter;
  if (typeof splitRatio === "number" && Number.isFinite(splitRatio))
    result.splitRatio = clampSplitRatio(splitRatio);
  if (typeof sidebarCollapsed === "boolean") result.sidebarCollapsed = sidebarCollapsed;
  if (typeof calcPanelOpen === "boolean") result.calcPanelOpen = calcPanelOpen;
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
      openCalcPanel: () => set({ calcPanelOpen: true, dockTab: "calc" }),
      setMainView: (view) => set({ mainView: view }),
      setRibbonTab: (tab) => set({ ribbonTab: tab }),
      setCalcPanelWidth: (width_px) => set({ calcPanelWidth_px: clampCalcPanelWidth(width_px) }),
      setSidebarWidth: (width_px) => set({ sidebarWidth_px: clampSidebarWidth(width_px) }),
      setBottomDrawerOpen: (open) => set({ bottomDrawerOpen: open }),
      openDrawer: (tab) => set({ bottomDrawerOpen: true, drawerTab: tab }),
      setDrawerTab: (tab) => set({ drawerTab: tab }),
      setPlanView: (view) => set({ planView: view }),
      setActivePane: (pane) => set({ activePane: pane }),
      setSplitRatio: (ratio) => set({ splitRatio: clampSplitRatio(ratio) }),
      setLoadFilter: (filter) => set({ loadFilter: filter }),
      chooseDockTab: (tab) =>
        set((state) => ({
          dockTab: tab,
          calcChosen: tab === "drawing" ? state.calcChosen : tab === "calc",
        })),
      showSelection: () =>
        set((state) => ({
          calcPanelOpen: true,
          dockTab:
            state.dockTab === "drawing" ? "drawing" : state.calcChosen ? "calc" : "properties",
        })),
      openDrawingTab: () => set({ calcPanelOpen: true, dockTab: "drawing" }),
      leaveDrawingTab: () =>
        set((state) =>
          state.dockTab === "drawing" ? { dockTab: state.calcChosen ? "calc" : "properties" } : {},
        ),
      setShowSizes: (show) => set({ showSizes: show }),
      toggleRibbon: () => set((state) => ({ ribbonMinimised: !state.ribbonMinimised })),
      setUnderlaySnap: (on) => set({ underlaySnap: on }),
      setColour3dChoice: (mode) => set({ colour3dChoice: mode }),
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
        dockTab:
          state.dockTab === "drawing" ? (state.calcChosen ? "calc" : "properties") : state.dockTab,
        calcChosen: state.calcChosen,
        showSizes: state.showSizes,
        ribbonMinimised: state.ribbonMinimised,
        underlaySnap: state.underlaySnap,
        colour3dChoice: state.colour3dChoice,
        splitRatio: state.splitRatio,
        loadFilter: state.loadFilter,
      }),
      merge: (saved, current) => ({ ...current, ...readPersisted(saved) }),
    },
  ),
);
