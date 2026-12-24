import { beforeEach, describe, expect, it, vi } from "vitest";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "./layoutStore";

function save(value: string): void {
  window.localStorage.setItem(LAYOUT_STORAGE_KEY, value);
}

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

describe("layoutStore", () => {
  it("starts with the sidebar expanded, calc panel open at 360 px and drawer closed", () => {
    const state = useLayoutStore.getState();
    expect(state.sidebarCollapsed).toBe(false);
    expect(state.calcPanelOpen).toBe(true);
    expect(state.calcPanelWidth_px).toBe(360);
    expect(state.bottomDrawerOpen).toBe(false);
  });

  it("clamps the calc panel width to 280–640 px", () => {
    useLayoutStore.getState().setCalcPanelWidth(100);
    expect(useLayoutStore.getState().calcPanelWidth_px).toBe(280);
    useLayoutStore.getState().setCalcPanelWidth(5000);
    expect(useLayoutStore.getState().calcPanelWidth_px).toBe(640);
  });

  it("saves sidebar and calc panel state but not the drawer or the main view", () => {
    useLayoutStore.getState().toggleSidebar();
    useLayoutStore.getState().toggleCalcPanel();
    useLayoutStore.getState().setCalcPanelWidth(500);
    useLayoutStore.getState().setBottomDrawerOpen(true);
    useLayoutStore.getState().setMainView("quickBeam");

    expect(useLayoutStore.getState().sidebarCollapsed).toBe(true);
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state: Record<string, unknown>;
    };
    expect(saved.state).toEqual({
      sidebarCollapsed: true,
      calcPanelOpen: false,
      calcPanelWidth_px: 500,
      sidebarWidth_px: 256,
      // spec 10 step 2c: the dock tab, a chosen Calculations tab and the sizes toggle
      dockTab: "properties",
      calcChosen: false,
      showSizes: true,
      ribbonMinimised: false, // unit 3.5g-2
      underlaySnap: true, // spec 11 step 3b
      colour3dChoice: null, // spec 13 step 3: automatic until the user chooses
      splitRatio: 0.5, // spec 13 step 3
      loadFilter: "all", // spec 14 step 2c
    });
  });

  it("never saves the Drawing tab: a restart opens the tab the user would see", () => {
    useLayoutStore.getState().chooseDockTab("calc");
    useLayoutStore.getState().openDrawingTab();
    expect(useLayoutStore.getState()).toMatchObject({ dockTab: "drawing", calcPanelOpen: true });
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state?: { dockTab?: string };
    };
    expect(saved.state?.dockTab).toBe("calc");
    useLayoutStore.getState().showSelection(); // a selection keeps the Drawing tab
    expect(useLayoutStore.getState().dockTab).toBe("drawing");
    useLayoutStore.getState().leaveDrawingTab();
    expect(useLayoutStore.getState().dockTab).toBe("calc");
  });

  it("opens the calc panel and switches the main view", () => {
    useLayoutStore.getState().toggleCalcPanel();
    useLayoutStore.getState().openCalcPanel();
    useLayoutStore.getState().openCalcPanel();
    expect(useLayoutStore.getState().calcPanelOpen).toBe(true);
    expect(useLayoutStore.getState().mainView).toBe("canvas");
    useLayoutStore.getState().setMainView("quickBeam");
    expect(useLayoutStore.getState().mainView).toBe("quickBeam");
  });

  it("restores saved sidebar and calc panel state on restart", async () => {
    save(
      JSON.stringify({
        state: { sidebarCollapsed: true, calcPanelOpen: false, calcPanelWidth_px: 420 },
        version: 1,
      }),
    );
    await useLayoutStore.persist.rehydrate();
    const state = useLayoutStore.getState();
    expect(state.sidebarCollapsed).toBe(true);
    expect(state.calcPanelOpen).toBe(false);
    expect(state.calcPanelWidth_px).toBe(420);
  });

  it("ignores the old model tree open state (the explorer is always shown, unit 3.5f)", async () => {
    save(JSON.stringify({ state: { modelTreeOpen: true, sidebarCollapsed: true }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState()).not.toHaveProperty("modelTreeOpen");
    expect(useLayoutStore.getState().sidebarCollapsed).toBe(true);
  });

  it("restores a saved sidebar width, clamped to 200-480 px, and ignores a wrong type", async () => {
    save(JSON.stringify({ state: { sidebarWidth_px: 333 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(333);
    save(JSON.stringify({ state: { sidebarWidth_px: 9999 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(480);
    save(JSON.stringify({ state: { sidebarWidth_px: 10 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(200);
    useLayoutStore.setState({ sidebarWidth_px: 256 });
    save(JSON.stringify({ state: { sidebarWidth_px: "wide" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(256);
  });

  it("clamps an out-of-range saved width", async () => {
    save(JSON.stringify({ state: { calcPanelWidth_px: 9999 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().calcPanelWidth_px).toBe(640);
  });

  it("ignores a saved value of the wrong type", async () => {
    save(
      JSON.stringify({
        state: { sidebarCollapsed: "yes", calcPanelOpen: 1, calcPanelWidth_px: "wide" },
        version: 1,
      }),
    );
    await useLayoutStore.persist.rehydrate();
    const state = useLayoutStore.getState();
    expect(state.sidebarCollapsed).toBe(false);
    expect(state.calcPanelOpen).toBe(true);
    expect(state.calcPanelWidth_px).toBe(360);
  });

  it("restores a chosen 3D colour mode; the old colour3d key and unknown modes are automatic", async () => {
    save(JSON.stringify({ state: { colour3dChoice: "status" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().colour3dChoice).toBe("status");
    useLayoutStore.setState({ colour3dChoice: null });
    save(JSON.stringify({ state: { colour3d: "status" }, version: 1 })); // step 2's key
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().colour3dChoice).toBeNull();
    save(JSON.stringify({ state: { colour3dChoice: "rainbow" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().colour3dChoice).toBeNull();
  });

  it("restores the load filter; an unknown filter is ignored", async () => {
    save(JSON.stringify({ state: { loadFilter: "imposed" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().loadFilter).toBe("imposed");
    useLayoutStore.setState({ loadFilter: "all" });
    save(JSON.stringify({ state: { loadFilter: "wind" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().loadFilter).toBe("all");
  });

  it("restores the split ratio, clamped to 0.1-0.9; a wrong type is ignored", async () => {
    save(JSON.stringify({ state: { splitRatio: 0.3 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().splitRatio).toBe(0.3);
    save(JSON.stringify({ state: { splitRatio: 2 }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().splitRatio).toBe(0.9);
    useLayoutStore.setState({ splitRatio: 0.5 });
    save(JSON.stringify({ state: { splitRatio: "wide" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().splitRatio).toBe(0.5);
  });

  it("falls back to defaults when the saved data is not JSON", async () => {
    save("{not json");
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().sidebarCollapsed).toBe(false);
  });

  it("keeps working when storage is blocked", async () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });

    await useLayoutStore.persist.rehydrate();
    useLayoutStore.getState().toggleSidebar();
    expect(useLayoutStore.getState().sidebarCollapsed).toBe(true);

    getItem.mockRestore();
    setItem.mockRestore();
  });
});
