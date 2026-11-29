// The Elements tab's view switch (spec 13 step 1): the corner buttons and the ribbon's View
// group show the 2D plan or the 3D view, Split waits for step 3, zoom to fit goes to the view
// shown. The 3D view itself is replaced by a stand-in (jsdom has no WebGL); its geometry is
// tested in sceneGeometry.test.ts.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installPlacementReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "../shell/layoutStore";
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
});
