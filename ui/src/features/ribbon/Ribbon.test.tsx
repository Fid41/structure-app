// The ribbon (unit 3.5g-2): each tab's groups and commands, the Elements tools, disabled
// reasons, page commands, hiding and minimising, and fitting at 1366 / 1920 px.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installPlacementReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useValidationStore } from "../validation/validationStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "../shell/layoutStore";
import { groupModes, ribbonLevels, type RibbonGroup } from "./Ribbon";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
  resetQuickBeamStore();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

async function openApp(from = "load", project = true) {
  installPlacementReplay(from);
  if (project) await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  if (project) await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
}

const ribbon = (tab: string) => screen.getByRole("toolbar", { name: `${tab} tools` });
const groupsOf = (tab: string) =>
  within(ribbon(tab))
    .getAllByRole("group")
    .map((g) => g.getAttribute("aria-label"));
const commandsOf = (tab: string, group: string) =>
  within(within(ribbon(tab)).getByRole("group", { name: group }))
    .getAllByRole("button")
    .map((b) => b.textContent);
const button = (tab: string, name: string) => within(ribbon(tab)).getByRole("button", { name });
const reasonOf = (element: HTMLElement) =>
  document.getElementById(element.getAttribute("aria-describedby") ?? "")?.textContent;

describe("ribbon groups", () => {
  it("each tab's ribbon is named after it and holds its groups", async () => {
    await openApp();
    const expected: Record<string, string[]> = {
      Project: ["Project", "Quick Design"],
      Grids: ["Grid", "Lines", "View"],
      Storeys: ["Storeys", "Copy"],
      Elements: ["Select", "Structure", "Foundations", "Modify", "Draw", "Storey", "View"],
      Loads: ["Loads", "Show loads", "Library"],
      Soils: ["Soil profiles"],
      Results: ["Run", "Table"],
      Drawings: ["Drawings", "Schedules"],
      Reports: ["Reports"],
    };
    for (const [tab, groups] of Object.entries(expected)) {
      openTab(tab);
      expect(groupsOf(tab)).toEqual(groups);
    }
  });

  it("Elements: commands in order; options after Structure only with the wall or foundation tool", async () => {
    await openApp();
    expect(commandsOf("Elements", "Structure")).toEqual([
      "Column",
      "Beam",
      "Wall",
      "Slab",
      "Cantilever slab",
    ]);
    expect(commandsOf("Elements", "View")).toEqual(["2D", "3D", "Split", "Zoom to fit"]);
    expect(commandsOf("Elements", "Storey")).toEqual(["Copy storey…", "Underlay…"]);
    fireEvent.click(button("Elements", "Wall"));
    expect(useEditorStore.getState().tool).toBe("wall");
    expect(groupsOf("Elements")).toEqual([
      "Select",
      "Structure",
      "Wall options",
      "Foundations",
      "Modify",
      "Draw",
      "Storey",
      "View",
    ]);
    expect(
      within(ribbon("Elements")).getByRole("combobox", { name: "Wall to storey" }),
    ).toBeVisible();
    fireEvent.click(button("Elements", "Foundation"));
    expect(groupsOf("Elements")[2]).toBe("Foundation options");
    fireEvent.click(button("Elements", "Select"));
    expect(groupsOf("Elements")).not.toContain("Foundation options");
  });

  it("tool buttons set the tool and show it pressed; keys still work", async () => {
    await openApp();
    fireEvent.click(button("Elements", "Column"));
    expect(useEditorStore.getState().tool).toBe("column");
    expect(button("Elements", "Column")).toHaveAttribute("aria-pressed", "true");
    fireEvent.keyDown(window, { key: "b" });
    expect(button("Elements", "Beam")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(button("Elements", "Cantilever slab"));
    expect(useEditorStore.getState().tool).toBe("slab");
    fireEvent.click(button("Elements", "Chain beams"));
    expect(useEditorStore.getState().chain).toBe(false);
  });

  it("unavailable commands say why: Rotate and Delete need a selection; 3D and Split are live", async () => {
    await openApp("column-c1");
    const rotate = button("Elements", "Rotate 90°");
    expect(rotate).toBeDisabled();
    expect(reasonOf(rotate)).toBe("Select columns to rotate");
    expect(reasonOf(button("Elements", "Delete"))).toBe("Select elements to delete");
    expect(button("Elements", "3D")).toBeEnabled();
    expect(button("Elements", "Split")).toBeEnabled();
    act(() => useSelectionStore.getState().select(["element:C1"]));
    expect(button("Elements", "Rotate 90°")).toBeEnabled();
    expect(button("Elements", "Delete")).toBeEnabled();
    openTab("Loads");
    expect(reasonOf(button("Loads", "Area load…"))).toBe("Reading the loads…"); // spec 14 step 2a
    openTab("Results");
    expect(commandsOf("Results", "Run")).toEqual([
      "Validate",
      "Analyse",
      "Design",
      "Re-run out-of-date",
      "PDF",
    ]);
    expect(reasonOf(button("Results", "PDF"))).toBe("Run a design first");
  });

  it("page commands open the page with the field focused", async () => {
    await openApp();
    openTab("Storeys");
    fireEvent.click(button("Storeys", "Add storey"));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByLabelText("New storey name")),
    );
    openTab("Elements");
    fireEvent.click(button("Elements", "Copy storey…"));
    expect(useEditorStore.getState().copyStoreyOpen).toBe(true);
  });
});

describe("hiding and minimising", () => {
  it("no ribbon on the Start screen or in Quick Design", async () => {
    await openApp("load", false);
    expect(screen.queryByTestId("ribbon")).toBeNull();
    act(() => useLayoutStore.getState().setMainView("quickBeam"));
    expect(screen.queryByTestId("ribbon")).toBeNull();
  });

  it("double-clicking a tab minimises and restores it; the choice is remembered", async () => {
    await openApp();
    const tab = within(screen.getByRole("tablist", { name: "Pages" })).getByRole("tab", {
      name: "Elements",
    });
    fireEvent.doubleClick(tab);
    expect(screen.queryByTestId("ribbon")).toBeNull();
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state: { ribbonMinimised: boolean };
    };
    expect(saved.state.ribbonMinimised).toBe(true);
    fireEvent.doubleClick(tab);
    expect(ribbon("Elements")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Minimise the ribbon (double-click a tab)" }),
    );
    expect(useLayoutStore.getState().ribbonMinimised).toBe(true);
  });
});

describe("fitting", () => {
  // jsdom has no layout: the ribbon row's widths are modelled from what it shows. A large
  // button 60 px, a small one 34 px, a folded group 70 px, the tool options 330 px.
  let width = 0;
  const saved = {
    client: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
    scroll: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth"),
  };
  const isRibbon = (el: HTMLElement) => el.dataset.testid === "ribbon";
  beforeEach(() => {
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get(this: HTMLElement) {
        return isRibbon(this) ? width : 0;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", {
      configurable: true,
      get(this: HTMLElement) {
        if (!isRibbon(this)) return 0;
        let total = 0;
        for (const group of this.querySelectorAll<HTMLElement>('[role="group"]')) {
          const buttons = group.querySelectorAll("button").length;
          const mode = group.dataset.mode;
          if (group.getAttribute("aria-label")?.endsWith("options")) total += 330;
          else if (mode === "menu") total += 70;
          else total += buttons * (mode === "small" ? 34 : 60) + 12;
        }
        return total;
      },
    });
  });
  afterEach(() => {
    if (saved.client) Object.defineProperty(HTMLElement.prototype, "clientWidth", saved.client);
    if (saved.scroll) Object.defineProperty(HTMLElement.prototype, "scrollWidth", saved.scroll);
  });
  const modes = () =>
    Object.fromEntries(
      within(ribbon("Elements"))
        .getAllByRole("group")
        .map((g) => [g.getAttribute("aria-label"), g.getAttribute("data-mode")]),
    );

  it("1920: every group large", async () => {
    width = 1920;
    await openApp();
    expect(new Set(Object.values(modes()))).toEqual(new Set(["large"]));
  });

  it("1366 with the wall tool: groups from the right shrink, the wall options stay visible", async () => {
    width = 1366;
    await openApp();
    fireEvent.click(button("Elements", "Wall"));
    const m = modes();
    expect(m["Wall options"]).not.toBe("menu");
    expect(
      within(ribbon("Elements")).getByRole("combobox", { name: "Wall to storey" }),
    ).toBeVisible();
    expect(within(ribbon("Elements")).getByRole("checkbox", { name: "Core" })).toBeVisible();
    expect(m["View"]).toBe("small"); // the rightmost group shrinks first
    expect(m["Select"]).toBe("large");
    const row = screen.getByTestId("ribbon");
    expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth);
  });

  it("very narrow: groups fold into dropdowns, the options never do", async () => {
    width = 600;
    await openApp();
    fireEvent.click(button("Elements", "Wall"));
    const m = modes();
    expect(m["Wall options"]).toBe("small");
    expect(Object.values(m).filter((v) => v === "menu").length).toBeGreaterThan(0);
    // A folded group opens as a menu with its commands.
    fireEvent.keyDown(within(ribbon("Elements")).getByRole("button", { name: /^View/ }), {
      key: "Enter",
    });
    const menu = await screen.findByRole("menu");
    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((i) => i.textContent),
    ).toEqual(["2D", "3D", "Split", "Zoom to fitF"]);
  });

  it("levels: groups from the right turn small, then fold; options never fold", () => {
    const g = (id: string, extra: Partial<RibbonGroup> = {}): RibbonGroup => ({
      id,
      label: id,
      commands: [{ id, label: id, icon: () => null, run: () => undefined }] as never,
      ...extra,
    });
    const groups = [g("a"), g("opts", { commands: [], content: "x", noMenu: true }), g("b")];
    expect(ribbonLevels(groups)).toBe(5);
    expect(groupModes(groups, 1)).toEqual(["large", "large", "small"]);
    expect(groupModes(groups, 3)).toEqual(["small", "small", "small"]);
    expect(groupModes(groups, 5)).toEqual(["menu", "small", "menu"]);
  });
});

describe("every unavailable command says why", () => {
  // A disabled button gets no pointer events, so its reason must be the button's description
  // and the tooltip must sit on a focusable wrapper (founder bug: Place foundation showed
  // the not-allowed cursor with no reason).
  const TABS = ["Project", "Grids", "Storeys", "Elements", "Loads", "Soils", "Results"];
  const TOOLS = ["select", "column", "beam", "slab", "wall", "foundation"] as const;

  function checkDisabled(container: HTMLElement, where: string): number {
    const disabled = within(container)
      .queryAllByRole("button")
      .filter((b) => (b as HTMLButtonElement).disabled);
    for (const b of disabled) {
      const name = `${where}: ${b.getAttribute("aria-label") ?? b.textContent}`;
      expect(reasonOf(b)?.trim(), name).toBeTruthy();
      expect(b.parentElement?.getAttribute("tabindex"), name).toBe("0");
    }
    return disabled.length;
  }

  it("on every tab, with every Elements tool, and in Model actions", async () => {
    await openApp();
    let checked = checkDisabled(screen.getByRole("toolbar", { name: "Model actions" }), "Model");
    for (const tab of TABS) {
      openTab(tab);
      if (tab !== "Elements") {
        checked += checkDisabled(ribbon(tab), tab);
        continue;
      }
      for (const tool of TOOLS) {
        act(() => useEditorStore.getState().setTool(tool));
        checked += checkDisabled(ribbon(tab), `${tab} (${tool} tool)`);
      }
    }
    // Rotate, Delete, 3D-coming, Place foundation (no soil) and others are disabled here
    expect(checked).toBeGreaterThan(5);
    openTab("Elements");
    expect(button("Elements", "Place foundation")).toBeDisabled();
  });

  it("Validate says why while the model check runs", async () => {
    await openApp();
    act(() => useValidationStore.setState({ running: true }));
    const actions = screen.getByRole("toolbar", { name: "Model actions" });
    const validate = within(actions).getByRole("button", { name: "Validate" });
    expect(validate).toBeDisabled();
    expect(reasonOf(validate)).toBe("The model check is running");
    checkDisabled(actions, "Model");
  });

  it("without a project, in Model actions", async () => {
    await openApp("load", false);
    const count = checkDisabled(screen.getByRole("toolbar", { name: "Model actions" }), "Model");
    expect(count).toBeGreaterThanOrEqual(4);
  });
});
