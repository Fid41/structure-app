// The Elements tab's view switch (spec 13 step 1): the corner buttons and the ribbon's View
// group show the 2D plan or the 3D view, Split waits for step 3, zoom to fit goes to the view
// shown. The 3D view itself is replaced by a stand-in (jsdom has no WebGL); its geometry is
// tested in sceneGeometry.test.ts.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "../shell/layoutStore";
import { Filters3D, Legend3D } from "./Overlays3D";
import { applyPick } from "./pick";
import { buildPrisms } from "./sceneGeometry";
import { useView3dStore } from "./view3dStore";

vi.mock("./View3D", () => ({
  View3D: () => {
    const view = useGridsStoreysStore((s) => s.view);
    const count = view === null ? 0 : buildPrisms(view).length;
    return <section aria-label="3D view">{`${String(count)} prisms`}</section>;
  },
}));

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
const ribbonButton = (label: string) =>
  within(screen.getByRole("toolbar", { name: "Elements tools" })).getByRole("button", {
    name: new RegExp(`^${label}`),
  });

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

  it("Split waits for step 3; the ribbon's 2D / 3D do the same as the corner", async () => {
    await openApp();
    const split = within(corner()).getByRole("button", { name: "Split" });
    expect(split).toBeDisabled();
    expect(split).toHaveAttribute("title", "Coming in spec 13 step 3");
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

describe("legend and filters", () => {
  it("the legend names every status with glyph and word; Type lists the types; the mode is saved", () => {
    render(<Legend3D />);
    const legend = screen.getByRole("region", { name: "Legend" });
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
    expect(window.localStorage.getItem(LAYOUT_STORAGE_KEY)).toContain('"colour3d":"type"');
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
