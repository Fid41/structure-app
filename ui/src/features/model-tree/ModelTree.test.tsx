import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import session from "../../api/generated/fixtures/grids-storeys-session.json";
import { AppProviders } from "../../test/AppProviders";
import { useCanvasStore } from "../canvas/canvasStore";
import { FIT_MARGIN_px } from "../canvas/gridShapes";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { fitTo } from "../canvas/transform";
import { useEditorStore } from "../editor/editorStore";
import { GridsStoreysScreen } from "../grids-storeys/GridsStoreysScreen";
import { useGridsStoreysStore, type GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import { Sidebar } from "../shell/Sidebar";
import { TopBar } from "../shell/TopBar";

// Recorded engine views (engine/tests/api/test_ui_fixture_plan_view.py). Sample project:
// grids G1 (orthogonal) and G2 (skewed, hidden); storeys GF ±0.000 and L1 +3.500;
// GF 2 columns + 1 wall; L1 1 column, 2 beams, 2 slabs, 1 wall; 3 foundations.
const SAMPLE = plan.sample as GridsStoreysView;
const G2_HIDDEN = plan.g2_hidden_m as GridsStoreysView; // G1 visible, G2 hidden
const SIZE = { width: 1000, height: 600 };

const descriptors = {
  clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
};
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => SIZE.width,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => SIZE.height,
  });
});
afterAll(() => {
  for (const [name, descriptor] of Object.entries(descriptors)) {
    if (descriptor) Object.defineProperty(HTMLElement.prototype, name, descriptor);
  }
});

const setGridVisible = vi.fn(() => Promise.resolve(true));
// Stands in for the engine: echoes the expanded keys back into the view, as the engine does
// for known keys (the real request is replayed in GridsStoreys.test.tsx).
const setTreeExpanded = vi.fn((expanded: string[]) => {
  const view = useGridsStoreysStore.getState().view;
  if (view) useGridsStoreysStore.setState({ view: { ...view, tree_expanded: expanded } });
  return Promise.resolve(true);
});

function withExpanded(expanded: string[]): GridsStoreysView {
  return { ...SAMPLE, tree_expanded: expanded };
}

function defined<T>(value: T | null | undefined, what: string): T {
  if (value === null || value === undefined) throw new Error(`missing ${what}`);
  return value;
}

beforeEach(() => {
  setGridVisible.mockClear();
  setTreeExpanded.mockClear();
  // An open project, as the engine sent it in the recorded session.
  const response = defined(session.steps[0], "recorded step").response as Record<string, unknown>;
  const opened = Object.fromEntries(Object.entries(response).filter(([k]) => k !== "view"));
  useProjectStore.setState({ opened: { ...opened, notice: null } as never });
  useGridsStoreysStore.setState({
    view: SAMPLE,
    pendingExpanded: null,
    setGridVisible,
    setTreeExpanded,
  });
  useLayoutStore.setState({ sidebarCollapsed: false, modelTreeOpen: false, mainView: "canvas" });
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
});

function Harness() {
  const mainView = useLayoutStore((s) => s.mainView);
  return (
    <AppProviders>
      <TopBar />
      <div className="flex">
        <Sidebar />
        {mainView === "gridsStoreys" ? <GridsStoreysScreen /> : <PlanCanvas />}
      </div>
    </AppProviders>
  );
}

function openTree() {
  const view = render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "Elements" }));
  return view;
}

const tree = () => screen.getByRole("tree", { name: "Model tree" });
const rowKeys = () =>
  within(tree())
    .getAllByRole("treeitem")
    .map((r) => r.getAttribute("data-key"));
const row = (key: string) => {
  const found = within(tree())
    .getAllByRole("treeitem")
    .find((r) => r.getAttribute("data-key") === key);
  if (!found) throw new Error(`no row ${key}; rows: ${rowKeys().join(", ")}`);
  return found;
};
const storeyPicker = () => screen.getByRole("combobox", { name: "Storey" }) as HTMLSelectElement;
const gridLines = (container: HTMLElement) => [
  ...container.querySelectorAll('[data-konva="Line"][data-name="grid-line"]'),
];

describe("model tree in the sidebar", () => {
  it("with the tree closed: the full section list, Quick Design and collapse below", () => {
    render(<Harness />);
    const nav = screen.getByRole("navigation", { name: "Sidebar" });
    expect(nav).toHaveStyle({ width: "256px" }); // the remembered sidebar width
    expect(screen.queryByRole("tree")).toBeNull();
    expect(screen.queryByRole("list", { name: "Sections" })).toBeNull();
    // Labels are visible text.
    expect(within(nav).getByRole("button", { name: "Elements" })).toHaveTextContent("Elements");
    expect(within(nav).getByRole("button", { name: "Loads" })).toHaveTextContent("Loads");
    expect(within(nav).getByRole("heading", { name: "Quick Design" })).toBeInTheDocument();
    expect(within(nav).getByRole("button", { name: "Elements" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("with the tree open: sections fold into an icon row and the tree fills the rest", () => {
    useLayoutStore.setState({ mainView: "canvas" });
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Elements" }));
    const nav = screen.getByRole("navigation", { name: "Sidebar" });
    expect(nav).toHaveStyle({ width: "256px" }); // same width: the user sizes the sidebar
    const icons = within(nav).getByRole("list", { name: "Sections" });
    const names = within(icons)
      .getAllByRole("button")
      .map((b) => b.getAttribute("aria-label"));
    expect(names).toEqual([
      "Project",
      "Grids & Storeys",
      "Elements",
      "Loads",
      "Soils",
      "Results",
      "Drawings",
      "Reports",
      "Quick Design: Beam",
      "Collapse sidebar (Ctrl+B)",
    ]);
    // Icons only: no visible label text, the Quick Design heading is gone.
    for (const button of within(icons).getAllByRole("button")) {
      expect(button).toHaveTextContent("");
      expect(button.tabIndex).toBe(0);
    }
    expect(within(nav).queryByRole("heading", { name: "Quick Design" })).toBeNull();
    // Elements shows as active; the tree sits in the remaining height and scrolls.
    const elements = within(icons).getByRole("button", { name: "Elements" });
    expect(elements).toHaveAttribute("aria-expanded", "true");
    expect(elements.className).toContain("text-accent");
    const treeBox = screen.getByTestId("model-tree-box");
    expect(treeBox).toContainElement(tree());
    expect(treeBox.className).toContain("flex-1");
    expect(treeBox.className).toContain("min-h-0");
    expect(treeBox.className).toContain("overflow-auto");
    // Positioned, so the visually hidden row labels (absolute) stay clipped inside it and
    // cannot make the page scroll.
    expect(treeBox.className).toContain("relative");
    // Elements in the icon row closes the tree and restores the list.
    fireEvent.click(elements);
    expect(screen.queryByRole("tree")).toBeNull();
    expect(screen.queryByRole("list", { name: "Sections" })).toBeNull();
    expect(screen.getByRole("button", { name: "Elements" })).toHaveTextContent("Elements");
    expect(useLayoutStore.getState().modelTreeOpen).toBe(false);
  });

  it("the icon row shows the active section and names each icon in a tooltip", async () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Elements" }));
    const icons = screen.getByRole("list", { name: "Sections" });
    const grids = within(icons).getByRole("button", { name: "Grids & Storeys" });
    expect(grids.className).not.toContain("text-accent");
    act(() => grids.focus());
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Grids & Storeys");
    fireEvent.click(grids);
    // The tree stays open beside the Grids & Storeys screen; Grids & Storeys is current.
    const again = within(screen.getByRole("list", { name: "Sections" })).getByRole("button", {
      name: "Grids & Storeys",
    });
    expect(again).toHaveAttribute("aria-current", "page");
    expect(again.className).toContain("text-accent");
    act(() =>
      within(screen.getByRole("list", { name: "Sections" }))
        .getByRole("button", { name: "Elements" })
        .focus(),
    );
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Elements: close the model tree");
  });

  it("Quick Design: Beam in the icon row opens the beam form and shows as active", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Elements" }));
    const beam = within(screen.getByRole("list", { name: "Sections" })).getByRole("button", {
      name: "Quick Design: Beam",
    });
    fireEvent.click(beam);
    expect(useLayoutStore.getState().mainView).toBe("quickBeam");
    expect(
      within(screen.getByRole("list", { name: "Sections" })).getByRole("button", {
        name: "Quick Design: Beam",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("is not shown in a collapsed sidebar or without a project", () => {
    useLayoutStore.setState({ modelTreeOpen: true, sidebarCollapsed: true });
    const { unmount } = render(<Harness />);
    expect(screen.queryByRole("tree")).toBeNull();
    unmount();
    useLayoutStore.setState({ sidebarCollapsed: false });
    useProjectStore.setState({ opened: null });
    render(<Harness />);
    expect(screen.queryByRole("tree")).toBeNull();
  });
});

describe("explorer structure", () => {
  it("renders the engine's tree with its default expanded nodes", () => {
    openTree();
    expect(rowKeys()).toEqual([
      "project",
      "grids",
      "grid:G1",
      "grid:G2",
      "storeys",
      "storey:L1",
      "storey:GF",
      "foundations",
    ]);
    expect(row("project")).toHaveTextContent("Four-storey office, Lekki — Block A");
    expect(row("grids")).toHaveTextContent("Grids2"); // label + grey count
    expect(row("grid:G2")).toHaveTextContent("G2 · skewed 17.500°(hidden)");
    expect(row("storey:L1")).toHaveTextContent("Level 1+3.500");
    expect(row("storey:GF")).toHaveTextContent("●Ground floor(current storey)±0.000");
    expect(row("foundations")).toHaveTextContent("Foundations3");
    expect(row("project")).toHaveAttribute("aria-level", "1");
    expect(row("grid:G1")).toHaveAttribute("aria-level", "3");
    expect(row("grids")).toHaveAttribute("aria-expanded", "true");
    expect(row("grid:G1")).toHaveAttribute("aria-expanded", "false");
  });

  it("draws one indent guide per ancestor level and a type icon on every row", () => {
    useGridsStoreysStore.setState({
      view: withExpanded(["project", "grids", "grid:G1", "grid:G1/x"]),
    });
    openTree();
    const guides = (key: string) =>
      row(key).querySelectorAll('[data-testid="indent-guide"]').length;
    expect(guides("project")).toBe(0);
    expect(guides("grids")).toBe(1);
    expect(guides("grid:G1")).toBe(2);
    expect(guides("grid:G1/x/B")).toBe(4);
    for (const element of within(tree()).getAllByRole("treeitem")) {
      expect(element.querySelector("svg")).not.toBeNull();
    }
  });

  it("the chevron only expands; it does not select", () => {
    openTree();
    fireEvent.click(within(row("grid:G1")).getByRole("button", { name: "Expand G1 · orthogonal" }));
    expect(setTreeExpanded).toHaveBeenLastCalledWith(["project", "grids", "storeys", "grid:G1"]);
    expect(rowKeys()).toContain("grid:G1/x");
    expect(row("grid:G1/x")).toHaveTextContent("X lines2");
    expect(useSelectionStore.getState().selectedIds).toEqual([]);
    expect(useCanvasStore.getState().zoomTarget).toBeNull();
    fireEvent.click(
      within(row("grid:G1")).getByRole("button", { name: "Collapse G1 · orthogonal" }),
    );
    expect(setTreeExpanded).toHaveBeenLastCalledWith(["project", "grids", "storeys"]);
  });

  it("a folder label click toggles it (VS Code)", () => {
    openTree();
    fireEvent.click(row("grids"));
    expect(setTreeExpanded).toHaveBeenLastCalledWith(["project", "storeys"]);
    expect(rowKeys()).not.toContain("grid:G1");
    fireEvent.click(row("grids"));
    expect(setTreeExpanded).toHaveBeenLastCalledWith(["project", "storeys", "grids"]);
  });

  it("Collapse all leaves only the project open", () => {
    useGridsStoreysStore.setState({
      view: withExpanded(["project", "grids", "grid:G1", "storeys"]),
    });
    openTree();
    fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(setTreeExpanded).toHaveBeenLastCalledWith(["project"]);
    // Only the root stays expanded: its three folders show, closed.
    expect(rowKeys()).toEqual(["project", "grids", "storeys", "foundations"]);
  });

  it("a selected row has the tint and the accent bar; others do not", () => {
    openTree();
    fireEvent.click(row("grid:G1"));
    expect(row("grid:G1")).toHaveAttribute("aria-selected", "true");
    expect(row("grid:G1").className).toContain("bg-selection");
    expect(within(row("grid:G1")).getByTestId("selection-bar").className).toContain("bg-accent");
    expect(row("grid:G2")).toHaveAttribute("aria-selected", "false");
    expect(within(row("grid:G2")).queryByTestId("selection-bar")).toBeNull();
    expect(row("grid:G2").className).toContain("hover:bg-bg");
    // Keyboard focus draws a stronger outline inside the row.
    expect(row("grid:G1").className).toContain("focus-visible:outline-2");
    expect(row("grid:G1").className).toContain("focus-visible:outline-accent");
    // Folders are not selectable.
    expect(row("grids")).not.toHaveAttribute("aria-selected");
  });
});

describe("selecting in the explorer", () => {
  it("a grid click selects it, draws it in the accent colour and zooms to it", () => {
    const style = document.createElement("style");
    style.textContent = ":root { --token-text-muted: #5c6670; --token-accent: #0b7373; }";
    document.head.append(style);
    const { container } = openTree();
    fireEvent.click(row("grid:G1"));
    expect(useSelectionStore.getState().selectedIds).toEqual(["grid:G1"]);
    const g1 = defined(SAMPLE.grids[0], "grid G1");
    expect(useCanvasStore.getState().transform).toEqual(fitTo(g1.extent, SIZE, FIT_MARGIN_px));
    expect(useCanvasStore.getState().fitted).toBe(false);
    const lines = gridLines(container);
    expect(lines).toHaveLength(g1.lines.length); // G2 is hidden
    for (const line of lines) expect(line.getAttribute("data-stroke")).toBe("#0b7373");
    style.remove();
  });

  it("a grid line click selects that line and highlights only it on the canvas", () => {
    const style = document.createElement("style");
    style.textContent = ":root { --token-text-muted: #5c6670; --token-accent: #0b7373; }";
    document.head.append(style);
    useGridsStoreysStore.setState({
      view: withExpanded(["project", "grids", "grid:G1", "grid:G1/x"]),
    });
    const { container } = openTree();
    fireEvent.click(row("grid:G1/x/B"));
    expect(useSelectionStore.getState().selectedIds).toEqual(["gridline:G1:B"]);
    expect(row("grid:G1/x/B")).toHaveTextContent("B6000");
    const strokes = gridLines(container).map((l) => [
      l.getAttribute("data-stroke"),
      l.getAttribute("data-strokewidth"),
    ]);
    // G1 lines in order A, B, 1, 2: only B is accent and 2 px.
    expect(strokes).toEqual([
      ["#5c6670", "1"],
      ["#0b7373", "2"],
      ["#5c6670", "1"],
      ["#5c6670", "1"],
    ]);
    style.remove();
  });

  it("a storey click makes it current, as the top-bar picker does, and back", () => {
    openTree();
    expect(storeyPicker().value).toBe("GF");
    fireEvent.click(row("storey:L1"));
    expect(useEditorStore.getState().currentStoreyId).toBe("L1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["storey:L1"]);
    expect(storeyPicker().value).toBe("L1");
    expect(row("storey:L1")).toHaveTextContent("(current storey)");
    fireEvent.change(storeyPicker(), { target: { value: "GF" } });
    expect(row("storey:GF")).toHaveTextContent("(current storey)");
    expect(row("storey:L1")).not.toHaveTextContent("(current storey)");
  });

  it("an element on another storey switches to that storey, then selects it", () => {
    useGridsStoreysStore.setState({
      view: withExpanded([
        "project",
        "storeys",
        "storey:L1",
        "storey:L1/beams",
        "storey:GF",
        "storey:GF/columns",
      ]),
    });
    openTree();
    expect(row("storey:L1/beams/B1")).toHaveTextContent("B1300 × 600 mm");
    fireEvent.click(row("storey:L1/beams/B1"));
    expect(useEditorStore.getState().currentStoreyId).toBe("L1");
    expect(storeyPicker().value).toBe("L1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:B1"]);
    // C1 spans both storeys: the row clicked decides the storey.
    fireEvent.click(row("storey:GF/columns/C1"));
    expect(useEditorStore.getState().currentStoreyId).toBe("GF");
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1"]);
  });

  it("double-click on a grid opens Grids & Storeys on that grid", () => {
    openTree();
    fireEvent.doubleClick(row("grid:G2"));
    expect(useLayoutStore.getState().mainView).toBe("gridsStoreys");
    expect(useSelectionStore.getState().selectedIds).toEqual(["grid:G2"]);
    const grids = screen.getByRole("group", { name: "Grids" });
    expect(within(grids).getByRole("button", { name: "G2 · skewed" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

describe("eye toggle", () => {
  it("asks the engine to show or hide the grid, without selecting it", () => {
    openTree();
    fireEvent.click(within(row("grid:G2")).getByRole("button", { name: "Show grid G2" }));
    expect(setGridVisible).toHaveBeenCalledWith("G2", true);
    fireEvent.click(within(row("grid:G1")).getByRole("button", { name: "Hide grid G1" }));
    expect(setGridVisible).toHaveBeenLastCalledWith("G1", false);
    expect(useSelectionStore.getState().selectedIds).toEqual([]);
  });

  it("the canvas draws only the grids the engine says are visible", () => {
    useGridsStoreysStore.setState({ view: plan.grids_m as GridsStoreysView });
    const { container } = openTree();
    expect(gridLines(container)).toHaveLength(10);
    act(() => useGridsStoreysStore.setState({ view: G2_HIDDEN }));
    expect(gridLines(container)).toHaveLength(5);
    expect(row("grid:G2")).toHaveTextContent("(hidden)");
  });

  it("tells the user when every grid is hidden", () => {
    const allHidden = {
      ...G2_HIDDEN,
      grids: G2_HIDDEN.grids.map((g) => ({ ...g, visible: false })),
    };
    useGridsStoreysStore.setState({ view: allHidden });
    const { container } = openTree();
    expect(gridLines(container)).toHaveLength(0);
    expect(
      screen.getByText("All grids are hidden. Show them in the model tree (Elements)."),
    ).toBeInTheDocument();
  });
});

describe("keyboard", () => {
  const key = (k: string) =>
    fireEvent.keyDown(defined(document.activeElement, "focused element"), { key: k });

  it("arrows move, expand, collapse and go to the parent; one row is the tab stop", () => {
    openTree();
    const rows = within(tree()).getAllByRole("treeitem");
    expect(rows.filter((r) => r.tabIndex === 0)).toHaveLength(1);
    defined(rows[0], "first row").focus();
    key("ArrowDown");
    expect(document.activeElement).toBe(row("grids"));
    key("ArrowDown");
    expect(document.activeElement).toBe(row("grid:G1"));
    key("ArrowRight"); // expand G1
    expect(row("grid:G1")).toHaveAttribute("aria-expanded", "true");
    key("ArrowRight"); // into G1
    expect(document.activeElement).toBe(row("grid:G1/x"));
    key("ArrowLeft"); // X lines is collapsed: go to the parent
    expect(document.activeElement).toBe(row("grid:G1"));
    key("ArrowLeft"); // collapse G1
    expect(row("grid:G1")).toHaveAttribute("aria-expanded", "false");
    key("End");
    expect(document.activeElement).toBe(row("foundations"));
    key("Home");
    expect(document.activeElement).toBe(row("project"));
    key("ArrowUp");
    expect(document.activeElement).toBe(row("project"));
  });

  it("Space selects a grid line, V toggles a grid, Enter opens a grid", () => {
    useGridsStoreysStore.setState({
      view: withExpanded(["project", "grids", "grid:G1", "grid:G1/y"]),
    });
    openTree();
    row("grid:G1/y/2").focus();
    key(" ");
    expect(useSelectionStore.getState().selectedIds).toEqual(["gridline:G1:2"]);
    row("grid:G1").focus();
    key("v");
    expect(setGridVisible).toHaveBeenCalledWith("G1", false);
    key("Enter");
    expect(useLayoutStore.getState().mainView).toBe("gridsStoreys");
  });

  it("Enter on a storey or an element makes its storey current", () => {
    useGridsStoreysStore.setState({
      view: withExpanded(["project", "storeys", "storey:L1", "storey:L1/slabs"]),
    });
    openTree();
    row("storey:L1/slabs/S2").focus();
    key("Enter");
    expect(useEditorStore.getState().currentStoreyId).toBe("L1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:S2"]);
    row("storey:GF").focus();
    key("Enter");
    expect(storeyPicker().value).toBe("GF");
  });
});
