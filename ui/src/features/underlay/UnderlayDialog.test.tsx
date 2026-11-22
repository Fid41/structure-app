// Underlay dialog (spec 11 step 2b-2b), against the recorded engine session
// (underlay-session.json, engine/tests/api/test_ui_fixture_underlay.py): every request the
// dialog sends equals the recorded one, in order.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  RECORDED_PATH,
  UNDERLAY_STEPS,
  installUnderlayReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import { FIT_MARGIN_px } from "../canvas/gridShapes";
import { fitTo, unionExtent } from "../canvas/transform";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { fitBounds, toScreen } from "./previewRender";
import { resetUnderlayStore, useUnderlayStore } from "./underlayStore";

const SIZE = { width: 400, height: 256 };
// The sample plan in stored units (0..120 000 × 0..90 000), fitted with the preview's margin.
const FITTED = fitBounds({ minX: 0, minY: 0, maxX: 120000, maxY: 90000 }, SIZE, 16);

class FakePath {
  moveTo() {}
  lineTo() {}
  closePath() {}
}
const saved = {
  width: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  height: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
  context: Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "getContext"),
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
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
    configurable: true,
    value: () => null,
  });
});
afterAll(() => {
  if (saved.width) Object.defineProperty(HTMLElement.prototype, "clientWidth", saved.width);
  if (saved.height) Object.defineProperty(HTMLElement.prototype, "clientHeight", saved.height);
  if (saved.context)
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", saved.context);
});

let engine: ReturnType<typeof installUnderlayReplay>;
const choose = vi.fn();

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  resetUnderlayStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  vi.stubGlobal("Path2D", FakePath);
  choose.mockReset();
  window.underlayFiles = { chooseDrawing: choose as never };
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  delete window.underlayFiles;
  uninstallFakeProjectEngine();
});

async function openPlan(from: string) {
  engine = installUnderlayReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, UNDERLAY_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
}

const showStorey = (id: string) => act(() => useEditorStore.getState().setCurrentStorey(id));
const tools = () => screen.getByRole("toolbar", { name: "Elements tools" });
const openUnderlay = () =>
  fireEvent.click(within(tools()).getByRole("button", { name: "Underlay…" }));
const dialog = () => screen.getByRole("dialog");
const sent = () =>
  engine.calls.filter((c) => c.path.includes("/underlays")).map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, UNDERLAY_STEPS);
    return [step.method, step.route, step.body];
  });
const chooseFile = async (path: string) => {
  choose.mockResolvedValueOnce({ chosen: true, path });
  fireEvent.click(within(dialog()).getByRole("button", { name: "Choose file…" }));
  await act(() => Promise.resolve());
};
const clickVertex = (x: number, y: number) => {
  const at = toScreen(FITTED, x, y);
  const canvas = within(dialog()).getByLabelText(/Drawing preview/);
  fireEvent.pointerDown(canvas, { clientX: at.x + 2, clientY: at.y - 2 });
  fireEvent.pointerUp(canvas, { clientX: at.x + 2, clientY: at.y - 2 });
};
const field = (label: string) => within(dialog()).getByLabelText(label);
const importButton = () => within(dialog()).getByRole("button", { name: "Import" });

describe("Underlay… in the plan toolbar", () => {
  it("opens the import dialog on a storey without an underlay, else its edit view", async () => {
    await openPlan("replace"); // Ground and First both have one
    openUnderlay();
    expect(useUnderlayStore.getState().mode).toEqual({
      kind: "edit",
      underlayId: "U1",
      drawingId: "D2",
    });
    expect(screen.getByRole("dialog", { name: "Underlay on Ground" })).toBeInTheDocument();
    fireEvent.click(within(dialog()).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("import", () => {
  it("cancel, DWG guidance, then inspect → layers, base point, A/1, 30°, Ground → Import", async () => {
    await openPlan("load");
    openUnderlay();
    expect(screen.getByRole("dialog", { name: "Import underlay" })).toBeInTheDocument();
    // A running inspect can be cancelled.
    await chooseFile("C:/drawings/plan.dxf");
    expect(within(dialog()).getByRole("status")).toHaveTextContent(
      "Reading (starting, 0 entities)…",
    );
    fireEvent.click(within(dialog()).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(within(dialog()).getByText("Cancelled")).toBeInTheDocument());
    // A DWG gets the engine's guidance in the Errors panel.
    await chooseFile("C:/drawings/plan.dwg");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "plan.dwg is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD",
      ]),
    );
    await chooseFile("C:/drawings/plan.dxf");
    await waitFor(() =>
      expect(within(dialog()).getByLabelText(/Drawing preview/)).toBeInTheDocument(),
    );
    // Layers off in the file start unticked; units from the file; reader memory shown.
    expect(field("Hidden (1)")).not.toBeChecked();
    expect(field("A-WALL (2)")).toBeChecked();
    expect(field("Drawing units")).toHaveValue("mm");
    expect(within(dialog()).getByText("Reader memory: 0.1 GB")).toBeInTheDocument();
    // Nothing to import before a base point is picked.
    expect(importButton()).toBeDisabled();
    clickVertex(10000, 0);
    expect(
      within(dialog()).getByText("Base point: snapped to a drawing vertex."),
    ).toBeInTheDocument();
    expect(field("On grid intersection")).toHaveDisplayValue("A/1");
    fireEvent.change(field("Rotation"), { target: { value: "30" } });
    expect(within(dialog()).getByText("40 %")).toBeInTheDocument(); // default opacity
    expect(field("Ground")).toBeChecked(); // the shown storey
    expect(field("First")).not.toBeChecked();
    fireEvent.click(importButton());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent()).toEqual(
      asRecorded(
        "cancel-start",
        "cancel",
        "dwg",
        "inspect",
        "inspect-done",
        "inspect-geometry",
        "import",
        "plan-geometry", // the plan draws it (step 3a)
      ),
    );
    expect(useGridsStoreysStore.getState().view?.underlays.map((u) => u.target_label)).toEqual([
      "A/1",
    ]);
  });

  it("units for a file without them; B/2, 60 %, Ground and First need Replace", async () => {
    await openPlan("import"); // Ground has plan.dxf (drawn on the plan)
    await waitFor(() => expect(sent()).toEqual(asRecorded("plan-geometry")));
    engine.calls.length = 0;
    showStorey("S2");
    openUnderlay();
    await chooseFile("C:/drawings/nounits.dxf");
    await waitFor(() => expect(field("Drawing units")).toHaveValue(""));
    fireEvent.change(field("Drawing units"), { target: { value: "mm" } });
    await waitFor(() =>
      expect(within(dialog()).getByLabelText(/Drawing preview/)).toBeInTheDocument(),
    );
    clickVertex(0, 0);
    const b2 = within(field("On grid intersection")).getByRole("option", { name: "B/2" });
    fireEvent.change(field("On grid intersection"), {
      target: { value: (b2 as HTMLOptionElement).value },
    });
    fireEvent.change(within(dialog()).getByRole("slider"), { target: { value: "60" } });
    expect(within(dialog()).getByText("60 %")).toBeInTheDocument();
    expect(field("First")).toBeChecked();
    fireEvent.click(field("Ground"));
    // Ground already has an underlay: Import waits for Replace.
    expect(importButton()).toBeDisabled();
    fireEvent.click(field("Replace the underlay on Ground (plan.dxf)"));
    const before = useCanvasStore.getState().transform;
    fireEvent.click(importButton());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent()).toEqual(
      asRecorded(
        "no-units",
        "no-units-done",
        "no-units-mm",
        "no-units-mm-done",
        "no-units-geometry",
        "replace",
        "drawing-geometry", // First, still shown, now draws D2 (step 3a)
      ),
    );
    // First stays shown; the plan zooms to its underlay and the grids (step 3a).
    const view = useGridsStoreysStore.getState().view;
    const u2 = view?.underlays.find((u) => u.storey_id === "S2");
    const fit = unionExtent(u2?.extent ?? null, view?.plan_extent ?? null);
    expect(fit).not.toBeNull();
    await waitFor(() =>
      expect(useCanvasStore.getState().transform).toEqual(fitTo(fit, SIZE, FIT_MARGIN_px)),
    );
    expect(useCanvasStore.getState().transform).not.toEqual(before);
    expect(useEditorStore.getState().currentStoreyId).toBe("S2");
  });
});

describe("edit", () => {
  it("rotation is applied, layers and opacity are sent at once, Remove", async () => {
    await openPlan("replace");
    openUnderlay(); // Ground: U1
    await waitFor(() =>
      expect(within(dialog()).getByLabelText(/Drawing preview/)).toBeInTheDocument(),
    );
    expect(within(dialog()).getByText("nounits.dxf · B/2 · 0.000°")).toBeInTheDocument();
    const apply = within(dialog()).getByRole("button", { name: "Apply placement" });
    expect(apply).toBeDisabled(); // nothing changed yet
    fireEvent.change(field("Rotation"), { target: { value: "45" } });
    fireEvent.click(apply);
    await waitFor(() =>
      expect(within(dialog()).getByText("nounits.dxf · B/2 · 45.000°")).toBeInTheDocument(),
    );
    fireEvent.click(field("A-DOOR (1)"));
    await waitFor(() => expect(field("A-DOOR (1)")).not.toBeChecked());
    const slider = within(dialog()).getByRole("slider");
    expect(slider).toHaveValue("60");
    fireEvent.change(slider, { target: { value: "70" } });
    fireEvent.pointerUp(slider);
    await waitFor(() =>
      expect(useGridsStoreysStore.getState().view?.underlays[0]?.opacity_percent).toBe(70),
    );
    fireEvent.click(within(dialog()).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    showStorey("S2");
    openUnderlay(); // First: U2
    fireEvent.click(within(dialog()).getByRole("button", { name: "Remove underlay" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const edits = engine.edits().map((c) => [c.method, c.path, c.body]);
    expect(edits).toEqual(asRecorded("rotate", "layers", "opacity", "remove"));
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});
