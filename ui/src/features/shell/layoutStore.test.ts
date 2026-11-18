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

  it("saves sidebar, calc panel and model tree state but not the drawer or the main view", () => {
    useLayoutStore.getState().toggleSidebar();
    useLayoutStore.getState().setModelTreeOpen(true);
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
      modelTreeOpen: true,
      // spec 10 step 2c: the dock tab, a chosen Calculations tab and the sizes toggle
      dockTab: "properties",
      calcChosen: false,
      showSizes: true,
    });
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

  it("restores the model tree open state and ignores a wrong type", async () => {
    save(JSON.stringify({ state: { modelTreeOpen: true }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().modelTreeOpen).toBe(true);
    useLayoutStore.setState({ modelTreeOpen: false });
    save(JSON.stringify({ state: { modelTreeOpen: "open" }, version: 1 }));
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState().modelTreeOpen).toBe(false);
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
