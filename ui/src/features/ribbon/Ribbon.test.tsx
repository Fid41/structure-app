// The ribbon (unit 3.5g-2, regrouped in spec 28): each tab's groups and commands, the tool
// tabs, disabled reasons, page commands, hiding and minimising, fitting, the before/after
// command inventory and the hidden (unbuilt) tools.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installPlacementReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openRibbonTab } from "../../test/tabs";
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
import { RIBBON_TABS } from "../shell/tabs";
import { useResultsView } from "../results/BeamsPage";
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
      File: ["Project", "Exchange", "Setup"],
      Home: ["Import", "Grid & storeys", "View"],
      "Grid & Storeys": ["Storeys", "Grid"],
      Columns: ["Create", "Edit", "Design", "Output"],
      Beams: ["Create", "Supports & loads", "Edit", "Design", "Output"],
      Slabs: ["Create", "Edit", "Design", "Output"],
      Walls: ["Create", "Edit"],
      Foundations: ["Create", "Soil", "Design", "Output"],
      Loads: ["Cases", "Assign", "Show loads", "Check"],
      Analysis: ["Run", "Results"],
      Design: ["Run", "Settings", "Review"],
      Detailing: ["Details", "Bars"],
      Reports: ["Report", "Export"],
    };
    for (const [tab, groups] of Object.entries(expected)) {
      openRibbonTab(tab);
      expect(groupsOf(tab), tab).toEqual(groups);
    }
  });

  it("member tabs: create, edit, design and output; tool options after Create with the tool", async () => {
    await openApp();
    openRibbonTab("Columns");
    expect(commandsOf("Columns", "Create")).toEqual(["Select", "Column"]);
    expect(commandsOf("Columns", "Edit")).toEqual(["Rotate 90°", "Delete", "Copy storey…"]);
    expect(commandsOf("Columns", "Output")).toEqual([
      "Columns table",
      "Member drawings",
      "Bar bending schedule",
    ]);
    openRibbonTab("Beams");
    expect(commandsOf("Beams", "Create")).toEqual(["Select", "Beam", "Chain beams", "Cantilever"]);
    expect(commandsOf("Beams", "Supports & loads")).toEqual(["Line load…", "Point load…"]);
    openRibbonTab("Walls");
    fireEvent.click(button("Walls", "Wall"));
    expect(useEditorStore.getState().tool).toBe("wall");
    expect(groupsOf("Walls")).toEqual(["Create", "Wall options", "Edit"]);
    expect(within(ribbon("Walls")).getByRole("combobox", { name: "Wall to storey" })).toBeVisible();
    openRibbonTab("Foundations");
    fireEvent.click(button("Foundations", "Foundation"));
    expect(groupsOf("Foundations")[1]).toBe("Foundation options");
    fireEvent.click(button("Foundations", "Select"));
    expect(groupsOf("Foundations")).not.toContain("Foundation options");
  });

  it("a tool picked by key or button shows its tab (from Home or a member tab only)", async () => {
    await openApp();
    expect(ribbon("Home")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "c" });
    expect(button("Columns", "Column")).toHaveAttribute("aria-pressed", "true");
    fireEvent.keyDown(window, { key: "b" });
    expect(button("Beams", "Beam")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(button("Beams", "Chain beams"));
    expect(useEditorStore.getState().chain).toBe(false);
    fireEvent.keyDown(window, { key: "w" });
    expect(ribbon("Walls")).toBeInTheDocument();
    // Loads (not Home nor a member tab) stays where the user put it.
    fireEvent.keyDown(window, { key: "Escape" });
    openRibbonTab("Loads");
    fireEvent.keyDown(window, { key: "s" });
    expect(useEditorStore.getState().tool).toBe("slab");
    expect(ribbon("Loads")).toBeInTheDocument();
  });

  it("unavailable commands say why: Rotate and Delete need a selection; Calc sheet PDF a result", async () => {
    await openApp("column-c1");
    openRibbonTab("Columns");
    const rotate = button("Columns", "Rotate 90°");
    expect(rotate).toBeDisabled();
    expect(reasonOf(rotate)).toBe("Select columns to rotate");
    expect(reasonOf(button("Columns", "Delete"))).toBe("Select elements to delete");
    act(() => useSelectionStore.getState().select(["element:C1"]));
    expect(button("Columns", "Rotate 90°")).toBeEnabled();
    expect(button("Columns", "Delete")).toBeEnabled();
    openRibbonTab("Loads");
    expect(reasonOf(button("Loads", "Area load…"))).toBe("Reading the loads…"); // spec 14 step 2a
    openRibbonTab("Analysis");
    expect(commandsOf("Analysis", "Run")).toEqual(["Validate", "Analyse", "Re-run out-of-date"]);
    openRibbonTab("Reports");
    expect(reasonOf(button("Reports", "Calc sheet PDF"))).toBe("Run a design first");
  });

  it("page commands open the page (with the field focused) and the results tables", async () => {
    await openApp();
    openRibbonTab("Grid & Storeys");
    fireEvent.click(button("Grid & Storeys", "Add storey"));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByLabelText("New storey name")),
    );
    fireEvent.click(button("Grid & Storeys", "Grid lines"));
    expect(useLayoutStore.getState().mainView).toBe("grids");
    fireEvent.click(button("Grid & Storeys", "Copy storey…"));
    expect(useEditorStore.getState().copyStoreyOpen).toBe(true);
    act(() => useEditorStore.getState().setCopyStoreyOpen(false));
    openRibbonTab("Design");
    fireEvent.click(button("Design", "Slabs table"));
    expect(useLayoutStore.getState().mainView).toBe("results");
    expect(useResultsView.getState().view).toBe("slabs");
    openRibbonTab("Foundations");
    fireEvent.click(button("Foundations", "Soil profiles"));
    expect(useLayoutStore.getState().mainView).toBe("soils");
  });
});

describe("hiding and minimising", () => {
  it("the File ribbon on the Start screen; no ribbon in Quick Design", async () => {
    await openApp("load", false);
    expect(ribbon("File")).toBeInTheDocument();
    act(() => useLayoutStore.getState().setMainView("quickBeam"));
    expect(screen.queryByTestId("ribbon")).toBeNull();
  });

  it("double-clicking a tab minimises and restores it; the choice is remembered", async () => {
    await openApp();
    const tab = within(screen.getByRole("tablist", { name: "Ribbon tabs" })).getByRole("tab", {
      name: "Home",
    });
    fireEvent.doubleClick(tab);
    expect(screen.queryByTestId("ribbon")).toBeNull();
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state: { ribbonMinimised: boolean };
    };
    expect(saved.state.ribbonMinimised).toBe(true);
    fireEvent.doubleClick(tab);
    expect(ribbon("Home")).toBeInTheDocument();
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
      within(screen.getByTestId("ribbon"))
        .getAllByRole("group")
        .map((g) => [g.getAttribute("aria-label"), g.getAttribute("data-mode")]),
    );

  it("1366: every tab fits with its groups large", async () => {
    width = 1366;
    await openApp();
    for (const tab of ["File", "Home", "Grid & Storeys", "Beams", "Loads", "Design"]) {
      openRibbonTab(tab);
      expect(new Set(Object.values(modes())), tab).toEqual(new Set(["large"]));
    }
  });

  it("narrow with the wall tool: groups from the right shrink, the wall options stay visible", async () => {
    width = 560; // Create 132, options 330, Edit 132: 594 too wide; Edit small (80): 542
    await openApp();
    fireEvent.keyDown(window, { key: "w" });
    const m = modes();
    expect(m["Wall options"]).not.toBe("menu");
    expect(within(ribbon("Walls")).getByRole("combobox", { name: "Wall to storey" })).toBeVisible();
    expect(within(ribbon("Walls")).getByRole("checkbox", { name: "Core" })).toBeVisible();
    expect(m["Edit"]).toBe("small"); // the rightmost group shrinks first
    expect(m["Create"]).toBe("large");
    const row = screen.getByTestId("ribbon");
    expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth);
  });

  it("very narrow: groups fold into dropdowns, the options never do", async () => {
    width = 300;
    await openApp();
    fireEvent.keyDown(window, { key: "w" });
    const m = modes();
    expect(m["Wall options"]).toBe("small");
    expect(Object.values(m).filter((v) => v === "menu").length).toBeGreaterThan(0);
    // A folded group opens as a menu with its commands.
    fireEvent.keyDown(within(ribbon("Walls")).getByRole("button", { name: /^Edit/ }), {
      key: "Enter",
    });
    const menu = await screen.findByRole("menu");
    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((i) => i.textContent),
    ).toEqual(["DeleteDel", "Copy storey…"]);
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
  const TOOL_TABS = [
    ["column", "Columns"],
    ["beam", "Beams"],
    ["slab", "Slabs"],
    ["wall", "Walls"],
    ["foundation", "Foundations"],
  ] as const;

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

  it("on every tab, with each tool in its tab, and in Model actions", async () => {
    await openApp();
    let checked = checkDisabled(screen.getByRole("toolbar", { name: "Model actions" }), "Model");
    for (const tab of RIBBON_TABS) {
      openRibbonTab(tab.label);
      checked += checkDisabled(ribbon(tab.label), tab.label);
    }
    // The tool options appear only in their tool's tab (with the tool active).
    for (const [tool, tab] of TOOL_TABS) {
      act(() => useEditorStore.getState().setTool(tool));
      openRibbonTab(tab);
      checked += checkDisabled(ribbon(tab), `${tab} (${tool} tool)`);
    }
    expect(checked).toBeGreaterThan(5);
    act(() => useEditorStore.getState().setTool("foundation"));
    openRibbonTab("Foundations");
    expect(button("Foundations", "Place foundation")).toBeDisabled();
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
