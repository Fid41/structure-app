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

function defined<T>(value: T | null | undefined, what: string): T {
  if (value === null || value === undefined) throw new Error(`missing ${what}`);
  return value;
}

beforeEach(() => {
  setGridVisible.mockClear();
  // An open project, as the engine sent it in the recorded session.
  const response = defined(session.steps[0], "recorded step").response as Record<string, unknown>;
  const opened = Object.fromEntries(Object.entries(response).filter(([k]) => k !== "view"));
  useProjectStore.setState({ opened: { ...opened, notice: null } as never });
  useGridsStoreysStore.setState({ view: SAMPLE, setGridVisible });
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
const item = (name: string | RegExp) => within(tree()).getByRole("treeitem", { name });
const rowTexts = () =>
  within(tree())
    .getAllByRole("treeitem")
    .map((r) => r.textContent);
const storeyPicker = () => screen.getByRole("combobox", { name: "Storey" }) as HTMLSelectElement;
const gridLines = (container: HTMLElement) => [
  ...container.querySelectorAll('[data-konva="Line"][data-name="grid-line"]'),
];

describe("model tree in the sidebar", () => {
  it("Elements opens and closes the tree; the sidebar widens while it is open", () => {
    render(<Harness />);
    const elements = screen.getByRole("button", { name: "Elements" });
    expect(elements).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("tree")).toBeNull();
    fireEvent.click(elements);
    expect(elements).toHaveAttribute("aria-expanded", "true");
    expect(tree()).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Sidebar" }).className).toContain("w-64");
    expect(useLayoutStore.getState().modelTreeOpen).toBe(true);
    fireEvent.click(elements);
    expect(screen.queryByRole("tree")).toBeNull();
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

  it("shows the engine's grids, storeys top-down, counts and foundations", () => {
    openTree();
    expect(rowTexts()).toEqual([
      "Grids (2)",
      "G1 · orthogonal",
      "G2 · skewed 17.500°(hidden)",
      "Storeys (2)",
      "Level 1+3.500",
      "●Ground floor(current storey)±0.000",
      "Elements· Ground floor",
      "Columns2",
      "Beams0",
      "Slabs0",
      "Walls1",
      "Foundations (3)",
    ]);
    expect(item("G1 · orthogonal")).toHaveAttribute("aria-level", "2");
    expect(item(/^Grids/)).toHaveAttribute("aria-expanded", "true");
    expect(within(item(/G2/)).getByRole("button", { name: "Show grid G2" })).toBeInTheDocument();
    expect(within(item(/G1/)).getByRole("button", { name: "Hide grid G1" })).toBeInTheDocument();
  });
});

describe("selecting in the tree", () => {
  it("a grid click selects it, draws it in the accent colour and zooms to it", () => {
    const style = document.createElement("style");
    style.textContent = ":root { --token-text-muted: #5c6670; --token-accent: #0b7373; }";
    document.head.append(style);
    const { container } = openTree();
    fireEvent.click(item("G1 · orthogonal"));
    expect(useSelectionStore.getState().selectedIds).toEqual(["grid:G1"]);
    expect(item("G1 · orthogonal")).toHaveAttribute("aria-selected", "true");
    const g1 = defined(SAMPLE.grids[0], "grid G1");
    expect(useCanvasStore.getState().transform).toEqual(fitTo(g1.extent, SIZE, FIT_MARGIN_px));
    expect(useCanvasStore.getState().fitted).toBe(false); // a user view: no auto refit
    const lines = gridLines(container);
    expect(lines).toHaveLength(g1.lines.length); // G2 is hidden
    for (const line of lines) {
      expect(line.getAttribute("data-stroke")).toBe("#0b7373");
      expect(line.getAttribute("data-strokewidth")).toBe("2");
    }
    style.remove();
  });

  it("a storey click makes it the current storey, as the top-bar picker does", () => {
    openTree();
    expect(storeyPicker().value).toBe("GF");
    fireEvent.click(item(/^Level 1/));
    expect(useEditorStore.getState().currentStoreyId).toBe("L1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["storey:L1"]);
    expect(storeyPicker().value).toBe("L1");
    expect(item(/^Elements/)).toHaveTextContent("Level 1");
    expect(item(/^Beams/)).toHaveTextContent("2");
    // ...and the picker moves the tree's current storey back.
    fireEvent.change(storeyPicker(), { target: { value: "GF" } });
    expect(item(/^Ground floor/)).toHaveTextContent("current storey");
    expect(item(/^Beams/)).toHaveTextContent("0");
  });

  it("double-click on a grid opens Grids & Storeys on that grid", () => {
    useGridsStoreysStore.setState({ view: SAMPLE });
    openTree();
    fireEvent.doubleClick(item(/G2/));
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
    fireEvent.click(within(item(/G2/)).getByRole("button", { name: "Show grid G2" }));
    expect(setGridVisible).toHaveBeenCalledWith("G2", true);
    fireEvent.click(within(item(/G1/)).getByRole("button", { name: "Hide grid G1" }));
    expect(setGridVisible).toHaveBeenLastCalledWith("G1", false);
    expect(useSelectionStore.getState().selectedIds).toEqual([]);
  });

  it("the canvas draws only the grids the engine says are visible", () => {
    useGridsStoreysStore.setState({ view: plan.grids_m as GridsStoreysView });
    const { container } = openTree();
    expect(gridLines(container)).toHaveLength(10);
    act(() => useGridsStoreysStore.setState({ view: G2_HIDDEN })); // the engine's response
    expect(gridLines(container)).toHaveLength(5);
    expect(item(/G2/)).toHaveTextContent("(hidden)");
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

  it("arrows move, collapse, expand and go to the parent; one row is the tab stop", () => {
    openTree();
    const rows = within(tree()).getAllByRole("treeitem");
    expect(rows.filter((r) => r.tabIndex === 0)).toHaveLength(1);
    defined(rows[0], "first row").focus();
    key("ArrowDown");
    expect(document.activeElement).toBe(item("G1 · orthogonal"));
    key("ArrowLeft"); // to the parent
    expect(document.activeElement).toBe(item(/^Grids/));
    key("ArrowLeft"); // collapse
    expect(item(/^Grids/)).toHaveAttribute("aria-expanded", "false");
    expect(within(tree()).queryByRole("treeitem", { name: /G1/ })).toBeNull();
    key("ArrowRight"); // expand
    expect(item(/^Grids/)).toHaveAttribute("aria-expanded", "true");
    key("ArrowRight"); // into the section
    expect(document.activeElement).toBe(item("G1 · orthogonal"));
    key("End");
    expect(document.activeElement).toBe(item(/^Foundations/));
    key("Home");
    expect(document.activeElement).toBe(item(/^Grids/));
    key("ArrowUp"); // already first
    expect(document.activeElement).toBe(item(/^Grids/));
    expect(item(/^Grids/).tabIndex).toBe(0);
  });

  it("Space selects, Enter opens, V toggles the grid's visibility", () => {
    openTree();
    item("G1 · orthogonal").focus();
    key(" ");
    expect(useSelectionStore.getState().selectedIds).toEqual(["grid:G1"]);
    expect(useLayoutStore.getState().mainView).toBe("canvas");
    key("v");
    expect(setGridVisible).toHaveBeenCalledWith("G1", false);
    key("Enter");
    expect(useLayoutStore.getState().mainView).toBe("gridsStoreys");
  });

  it("Enter on a storey makes it current", () => {
    openTree();
    item(/^Level 1/).focus();
    key("Enter");
    expect(useEditorStore.getState().currentStoreyId).toBe("L1");
    expect(storeyPicker().value).toBe("L1");
  });
});
