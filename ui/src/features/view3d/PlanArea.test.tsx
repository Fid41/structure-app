// The Elements tab's view switch (spec 13): the corner buttons and the ribbon's View group
// show the 2D plan, the 3D view or both (Split, step 3: selection and storey shared both
// ways, a divider with a saved ratio, F and zoom to fit on the pane last used). The 3D view itself is replaced by a stand-in (jsdom has no WebGL); its geometry is
// tested in sceneGeometry.test.ts.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  PLACEMENT_STEPS,
  RECORDED_PATH,
  installPlacementReplay,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "../shell/layoutStore";
import { Filters3D, Legend3D } from "./Overlays3D";
import { splitLimits } from "./PlanArea";
import { applyPick } from "./pick";
import { buildPrisms } from "./sceneGeometry";
import { useView3dStore } from "./view3dStore";
import { openRibbonTab } from "../../test/tabs";

vi.mock("./View3D", () => ({
  View3D: () => {
    const view = useGridsStoreysStore((s) => s.view);
    const count = view === null ? 0 : buildPrisms(view).length;
    const ids = useSelectionStore((s) => s.selectedIds);
    const selected = selectedOfKind(ids, "element").join(",");
    return (
      <section aria-label="3D view">{`${String(count)} prisms; selected ${selected}`}</section>
    );
  },
}));

const WIDTH_px = 1200; // every element's width in jsdom for these tests
const HEIGHT_px = 800;
const descriptors = {
  clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
};
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => WIDTH_px,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => HEIGHT_px,
  });
});
afterAll(() => {
  for (const [key, descriptor] of Object.entries(descriptors))
    if (descriptor) Object.defineProperty(HTMLElement.prototype, key, descriptor);
});

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  useView3dStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

async function openApp() {
  installPlacementReplay("column-c1");
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  // The project as the engine had it (the project fake opens an empty one).
  const { path, project, code_label, history } = stateAfter("column-c1", PLACEMENT_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
}

const corner = () => screen.getByRole("group", { name: "Plan or 3D view" });
const ribbonButton = (label: string) => {
  openRibbonTab("Home");
  return within(screen.getByRole("toolbar", { name: "Home tools" })).getByRole("button", {
    name: new RegExp(`^${label}`),
  });
};

describe("view switch", () => {
  it("the corner buttons switch between the plan and the 3D view of the same model", async () => {
    await openApp();
    expect(within(corner()).getByRole("button", { name: "2D Plan" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByRole("region", { name: "3D view" })).toBeNull();
    fireEvent.click(within(corner()).getByRole("button", { name: "3D" }));
    expect(await screen.findByRole("region", { name: "3D view" })).toHaveTextContent("2 prisms"); // C1, C2 in the recorded view;
    expect(within(corner()).getByRole("button", { name: "3D" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(ribbonButton("3D")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(corner()).getByRole("button", { name: "2D Plan" }));
    expect(screen.queryByRole("region", { name: "3D view" })).toBeNull();
  });

  it("the ribbon's 2D / 3D / Split do the same as the corner", async () => {
    await openApp();
    fireEvent.click(ribbonButton("Split"));
    expect(ribbonButton("Split")).toHaveAttribute("aria-pressed", "true");
    expect(within(corner()).getByRole("button", { name: "Split" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(await screen.findByRole("region", { name: "3D view" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Canvas" })).toBeInTheDocument();
    fireEvent.click(ribbonButton("3D"));
    expect(await screen.findByRole("region", { name: "3D view" })).toBeInTheDocument();
    fireEvent.click(ribbonButton("2D"));
    expect(screen.queryByRole("region", { name: "3D view" })).toBeNull();
  });

  it("zoom to fit asks the 3D view while it is shown; the choice is not saved", async () => {
    await openApp();
    fireEvent.click(within(corner()).getByRole("button", { name: "3D" }));
    await screen.findByRole("region", { name: "3D view" });
    fireEvent.click(ribbonButton("Zoom to fit"));
    expect(useView3dStore.getState().request?.kind).toBe("fit");
    const saved = window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}";
    expect(saved).not.toContain("planView");
  });

  it("a 3D pick opens the collapsed dock on Properties for that element and its storey", async () => {
    useLayoutStore.setState({ calcPanelOpen: false });
    await openApp();
    fireEvent.click(within(corner()).getByRole("button", { name: "3D" }));
    await screen.findByRole("region", { name: "3D view" });
    const view = useGridsStoreysStore.getState().view;
    const c2 = view === null ? undefined : buildPrisms(view).find((p) => p.id === "C2");
    if (view === null || c2 === undefined) throw new Error("C2 in the recorded view");
    // C2 spans Ground and First: a hit in its upper half is on First
    const first = view.storeys[1];
    if (!first) throw new Error("First");
    act(() => applyPick(view, { prism: c2, z_mm: first.bottom_mm + 100 }, false));
    expect(useLayoutStore.getState().calcPanelOpen).toBe(true);
    const panel = screen.getByRole("region", { name: "Properties" });
    expect(within(panel).getByRole("heading", { name: "C2" })).toBeInTheDocument();
    expect(useEditorStore.getState().currentStoreyId).toBe(first.id);
  });
});

describe("Esc", () => {
  it("clears the selection in the 3D view as in 2D; typing in a field keeps it", async () => {
    await openApp();
    for (const view of ["3D", "2D Plan", "Split"]) {
      fireEvent.click(within(corner()).getByRole("button", { name: view }));
      if (view !== "2D Plan") await screen.findByRole("region", { name: "3D view" });
      act(() => useSelectionStore.getState().select(["element:C1"]));
      fireEvent.keyDown(window, { key: "Escape" });
      expect(useSelectionStore.getState().selectedIds, view).toEqual([]);
    }
    fireEvent.click(within(corner()).getByRole("button", { name: "3D" }));
    act(() => useSelectionStore.getState().select(["element:C1"]));
    const field = document.createElement("input");
    document.body.append(field);
    fireEvent.keyDown(field, { key: "Escape" });
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1"]);
    field.remove();
  });
});

describe("split view", () => {
  const openSplit = async () => {
    await openApp();
    fireEvent.click(within(corner()).getByRole("button", { name: "Split" }));
    return screen.findByRole("region", { name: "3D view" });
  };
  const handle = () => screen.getByRole("separator", { name: "Resize the split" });
  const pane2d = () => screen.getByLabelText("2D pane");

  it("a plan selection shows in 3D; a 3D pick selects on the plan and shows its storey", async () => {
    const view3d = await openSplit();
    expect(within(pane2d()).getByRole("region", { name: "Canvas" })).toBeInTheDocument();
    act(() => useSelectionStore.getState().select(["element:C1"])); // as a plan click does
    expect(view3d).toHaveTextContent("selected C1");
    const view = useGridsStoreysStore.getState().view;
    const c2 = view === null ? undefined : buildPrisms(view).find((p) => p.id === "C2");
    const first = view?.storeys[1];
    if (view === null || c2 === undefined || !first) throw new Error("C2 and First");
    act(() => applyPick(view, { prism: c2, z_mm: first.bottom_mm + 100 }, false));
    expect(view3d).toHaveTextContent("selected C2");
    expect(screen.getByRole("combobox", { name: "Storey" })).toHaveValue(first.id);
    act(() => useCanvasStore.getState().setTransform({ scale: 0.05, tx: 100, ty: 500 }));
    const accent = getComputedStyle(document.documentElement)
      .getPropertyValue("--token-accent")
      .trim();
    const c2Shape = pane2d().querySelector('[data-konva="Line"][data-name="column"][data-id="C2"]');
    expect(c2Shape?.getAttribute("data-stroke")).toBe(accent);
  });

  it("the divider: 50/50, keys move it 16 px, limits keep 320 px a pane, double-click resets", async () => {
    await openSplit();
    expect(handle()).toHaveAttribute("aria-valuenow", "600");
    expect(handle()).toHaveAttribute("aria-valuemin", "320");
    expect(handle()).toHaveAttribute("aria-valuemax", "880");
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    expect(handle()).toHaveAttribute("aria-valuenow", "616");
    expect(useLayoutStore.getState().splitRatio).toBeCloseTo(616 / 1200, 9);
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    expect(handle()).toHaveAttribute("aria-valuenow", "584");
    fireEvent.keyDown(handle(), { key: "End" });
    expect(handle()).toHaveAttribute("aria-valuenow", "880");
    fireEvent.keyDown(handle(), { key: "Home" });
    expect(handle()).toHaveAttribute("aria-valuenow", "320");
    expect(pane2d()).toHaveStyle({ width: "320px" });
    expect(window.localStorage.getItem(LAYOUT_STORAGE_KEY)).toContain(
      `"splitRatio":${String(320 / 1200)}`,
    );
    fireEvent.doubleClick(handle());
    expect(handle()).toHaveAttribute("aria-valuenow", "600");
    expect(useLayoutStore.getState().splitRatio).toBe(0.5);
  });

  it("dragging the divider is clamped to the pane limits and saved on release", async () => {
    await openSplit();
    fireEvent.pointerDown(handle(), { clientX: 600 });
    fireEvent.pointerMove(window, { clientX: 1150 });
    expect(handle()).toHaveAttribute("aria-valuenow", "880");
    expect(useLayoutStore.getState().splitRatio).toBe(0.5); // live, not saved yet
    fireEvent.pointerUp(window);
    expect(useLayoutStore.getState().splitRatio).toBeCloseTo(880 / 1200, 9);
  });

  it("a saved ratio comes back; under 640 px the split stays half and half", async () => {
    expect(splitLimits(1200)).toEqual({ min_px: 320, max_px: 880 });
    expect(splitLimits(600)).toEqual({ min_px: 300, max_px: 300 });
    useLayoutStore.setState({ splitRatio: 0.25 });
    await openSplit();
    expect(handle()).toHaveAttribute("aria-valuenow", "320"); // 300 px would be under 320
  });

  it("F and zoom to fit act on the pane last used", async () => {
    await openSplit();
    act(() => useCanvasStore.setState({ fitted: false }));
    fireEvent.pointerDown(screen.getByLabelText("3D pane"));
    expect(useLayoutStore.getState().activePane).toBe("3d");
    fireEvent.click(ribbonButton("Zoom to fit"));
    expect(useView3dStore.getState().request?.kind).toBe("fit");
    fireEvent.keyDown(window, { key: "f" });
    expect(useCanvasStore.getState().fitted).toBe(false); // the plan ignores F
    fireEvent.pointerDown(pane2d());
    expect(useLayoutStore.getState().activePane).toBe("2d");
    const before = useView3dStore.getState().request?.n;
    fireEvent.click(ribbonButton("Zoom to fit"));
    expect(useCanvasStore.getState().fitted).toBe(true);
    expect(useView3dStore.getState().request?.n).toBe(before);
  });
});

describe("legend and filters", () => {
  it("automatic Type while nothing is designed; a chosen mode is saved; glyph and word", () => {
    render(<Legend3D />);
    const legend = screen.getByRole("region", { name: "Legend" });
    expect(within(legend).getByRole("button", { name: "Type" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(
      within(legend)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Column", "Beam", "Slab", "Wall", "Foundation"]);
    fireEvent.click(within(legend).getByRole("button", { name: "Status" }));
    expect(window.localStorage.getItem(LAYOUT_STORAGE_KEY)).toContain('"colour3dChoice":"status"');
    expect(
      within(legend)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["✓Pass", "✗Fail", "⟳Out of date", "–Not designed", "✗Override fail"]);
    fireEvent.click(within(legend).getByRole("button", { name: "Type" }));
    expect(
      within(legend)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Column", "Beam", "Slab", "Wall", "Foundation"]);
    expect(window.localStorage.getItem(LAYOUT_STORAGE_KEY)).toContain('"colour3dChoice":"type"');
  });

  it("storey selects set the range (All clears it); type toggles hide types", async () => {
    await openApp();
    const view = useGridsStoreysStore.getState().view;
    if (view === null) throw new Error("view");
    const [ground, first] = view.storeys;
    if (!ground || !first) throw new Error("storeys");
    render(<Filters3D view={view} />);
    const bar = screen.getByRole("toolbar", { name: "3D filters" });
    fireEvent.change(within(bar).getByLabelText("Storeys from"), { target: { value: first.id } });
    expect(useView3dStore.getState().storeys).toEqual({ from: first.id, to: first.id });
    fireEvent.change(within(bar).getByLabelText("to"), { target: { value: first.id } });
    fireEvent.change(within(bar).getByLabelText("Storeys from"), { target: { value: ground.id } });
    expect(useView3dStore.getState().storeys).toBeNull(); // Ground to First = every storey
    fireEvent.change(within(bar).getByLabelText("to"), { target: { value: ground.id } });
    fireEvent.click(within(bar).getByRole("button", { name: "All" }));
    expect(useView3dStore.getState().storeys).toBeNull();
    const beams = within(bar).getByRole("button", { name: "Beams" });
    fireEvent.click(beams);
    expect(beams).toHaveAttribute("aria-pressed", "false");
    expect(useView3dStore.getState().hiddenKinds).toEqual(["beam"]);
    fireEvent.click(beams);
    expect(useView3dStore.getState().hiddenKinds).toEqual([]);
  });
});
