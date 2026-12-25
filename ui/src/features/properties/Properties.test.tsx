// Properties tab and size labels (spec 10 step 2c-1), against recorded engine responses
// (placement-session.json): every edit is one set_property for the selected elements, sent
// on blur or Enter and checked against the recorded request.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  PLACEMENT_STEPS,
  RECORDED_PATH,
  installPlacementReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import type { ViewTransform } from "../canvas/transform";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "../shell/layoutStore";

const SIZE = { width: 1000, height: 600 };
// world (x, y) mm → screen (100 + 0.05 x, 500 − 0.05 y): C1 at A/1 (100, 500), C3 on line
// A at y 2000 (100, 400), C2 at C/1 (700, 500); B1 runs A/1 → B/1, its middle (250, 500).
const T: ViewTransform = { scale: 0.05, tx: 100, ty: 500 };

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
  if (descriptors.clientWidth)
    Object.defineProperty(HTMLElement.prototype, "clientWidth", descriptors.clientWidth);
  if (descriptors.clientHeight)
    Object.defineProperty(HTMLElement.prototype, "clientHeight", descriptors.clientHeight);
});

let engine: ReturnType<typeof installPlacementReplay>;

beforeEach(() => {
  window.localStorage.clear();
  useLayoutStore.setState(LAYOUT_DEFAULTS);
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

async function openPlan(from: string) {
  engine = installPlacementReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const shown = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  // The project as the engine had it after `from` (the project fake opens an empty one,
  // also when the shell asks for the current project on mount).
  const state = stateAfter(from, PLACEMENT_STEPS);
  const { path, project, code_label, history } = state;
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  act(() => useCanvasStore.getState().setTransform(T));
  return shown;
}

const canvas = () => screen.getByRole("region", { name: "Canvas" });
function click(x: number, y: number, shift = false): void {
  fireEvent.mouseMove(canvas(), { clientX: x, clientY: y });
  fireEvent.mouseDown(canvas(), { clientX: x, clientY: y, button: 0 });
  fireEvent.mouseUp(canvas(), { clientX: x, clientY: y, button: 0, shiftKey: shift });
}
const panel = () => screen.getByRole("region", { name: "Properties" });
const field = (label: string) => within(panel()).getByLabelText(label);
function commit(label: string, value: string): void {
  const input = field(label);
  fireEvent.change(input, { target: { value } });
  fireEvent.blur(input);
}
const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, PLACEMENT_STEPS);
    return [step.method, step.route, step.body];
  });
async function sends(...names: string[]): Promise<void> {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}
const texts = (container: HTMLElement, name: string) =>
  [...container.querySelectorAll(`[data-name="${name}"]`)].map((t) => t.textContent);

describe("properties tab", () => {
  it("a canvas click opens the collapsed dock on Properties with the element's values", async () => {
    useLayoutStore.setState({ calcPanelOpen: false });
    await openPlan("redo");
    click(100, 500); // C1
    expect(useLayoutStore.getState().calcPanelOpen).toBe(true);
    expect(screen.getByRole("tab", { name: "Properties" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(panel()).getByRole("heading", { name: "C1" })).toBeInTheDocument();
    expect(panel()).toHaveTextContent("Column");
    expect(field("b")).toHaveValue("230");
    expect(field("h")).toHaveValue("230");
    expect(field("Rotation")).toHaveValue("90");
    expect(field("From storey")).toHaveValue("S1");
    expect(field("To storey")).toHaveValue("S1");
    expect(within(panel()).queryByLabelText("Flanged (T or L beam)")).toBeNull();
  });

  it("a selection from the model explorer (the shared selection) also shows Properties", async () => {
    await openPlan("redo");
    act(() => useSelectionStore.getState().select(["element:B1"]));
    expect(within(panel()).getByRole("heading", { name: "B1" })).toBeInTheDocument();
    expect(panel()).toHaveTextContent("Beam");
    expect(field("Flanged (T or L beam)")).not.toBeChecked();
  });

  it("a manually chosen Calculations tab stays when a new element is selected", async () => {
    await openPlan("redo");
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Calculations" }));
    fireEvent.click(screen.getByRole("tab", { name: "Calculations" }));
    await waitFor(() => expect(useLayoutStore.getState().dockTab).toBe("calc"));
    click(100, 500);
    expect(useLayoutStore.getState().dockTab).toBe("calc");
    expect(useLayoutStore.getState().calcChosen).toBe(true);
  });
});

describe("editing", () => {
  it("b commits on blur only, once, and the column redraws at the new size", async () => {
    const { container } = await openPlan("redo");
    click(100, 500);
    const input = field("b");
    fireEvent.change(input, { target: { value: "3" } });
    fireEvent.change(input, { target: { value: "30" } });
    fireEvent.change(input, { target: { value: "300" } });
    expect(sent()).toEqual([]); // nothing per keystroke
    fireEvent.blur(input);
    await sends("props-c1-b");
    await waitFor(() => expect(texts(container, "element-size")).toContain("300×230"));
  });

  it("multi-select shows — where values differ and edits all at once", async () => {
    await openPlan("props-c1-b"); // C1 300×230, C3 230×230
    click(100, 500);
    click(100, 400, true);
    expect(within(panel()).getByRole("heading", { name: "2 elements" })).toBeInTheDocument();
    expect(field("b")).toHaveValue("");
    expect(field("b")).toHaveAttribute("placeholder", "—");
    expect(field("h")).toHaveValue("230");
    commit("h", "400");
    await sends("props-multi-h");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Undo Edit 2 elements: h_mm/ })).toBeEnabled(),
    );
  });

  it("a mixed column and beam selection shows only the shared fields", async () => {
    await openPlan("redo");
    click(100, 500);
    click(250, 500, true);
    expect(panel()).toHaveTextContent("Mixed");
    expect(within(panel()).getByLabelText("b")).toBeInTheDocument();
    expect(within(panel()).queryByLabelText("Rotation")).toBeNull();
    expect(within(panel()).queryByLabelText("Flanged (T or L beam)")).toBeNull();
  });

  it("rotation and storey range edits send their recorded requests", async () => {
    await openPlan("props-multi-h");
    click(100, 500);
    commit("Rotation", "45");
    await sends("props-c1-angle");
    click(700, 500); // C2 spans S1 to S2
    expect(field("To storey")).toHaveValue("S2");
    fireEvent.change(field("To storey"), { target: { value: "S1" } });
    await sends("props-c1-angle", "props-c2-storey-to");
  });

  it("a flange is sent only when both bf and hf are entered", async () => {
    await openPlan("props-c2-storey-to");
    click(250, 500); // B1
    fireEvent.click(field("Flanged (T or L beam)"));
    commit("Flange width bf", "900");
    await act(() => Promise.resolve());
    expect(sent()).toEqual([]);
    commit("Flange depth hf", "150");
    await sends("props-b1-flange");
  });

  it("a refused value shows the saved one again and goes to the Errors panel", async () => {
    await openPlan("props-b1-flange");
    click(100, 400); // C3
    commit("b", "230.5");
    await sends("props-bad-b");
    await waitFor(() => expect(field("b")).toHaveValue("230"));
    expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
      "C3: b_mm: 230.5 mm: use whole millimetres",
    ]);
  });

  it("Ctrl+Z undoes the last property edit", async () => {
    await openPlan("props-b1-flange");
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("props-undo");
  });
});

describe("delete", () => {
  it("Delete asks first, listing the dependents; Cancel sends nothing more", async () => {
    await openPlan("slab-on-b1");
    click(250, 500); // B1
    fireEvent.keyDown(window, { key: "Delete" });
    await sends("delete-preview"); // the engine's dry run: nothing changes
    const dialog = await screen.findByRole("dialog", { name: "Delete B1?" });
    expect(dialog).toHaveTextContent("Deleted: B1 (beam)");
    expect(dialog).toHaveTextContent("Also deleted with them: S1 (slab)");
    expect(dialog).toHaveTextContent("You can undo this with Ctrl+Z.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent()).toEqual(asRecorded("delete-preview"));
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:B1"]);
  });

  it("confirming deletes in one command; Ctrl+Z brings the beam and its slab back", async () => {
    const { container } = await openPlan("slab-on-b1");
    click(250, 500);
    fireEvent.click(within(panel()).getByRole("button", { name: "Delete (Del)" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete B1?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await sends("delete-preview", "delete-b1");
    await waitFor(() => expect(useSelectionStore.getState().selectedIds).toEqual([]));
    const beams = () =>
      [...container.querySelectorAll('[data-konva="Line"][data-name="beam"]')].map((b) =>
        b.getAttribute("data-id"),
      );
    await waitFor(() => expect(beams()).not.toContain("B1"));
    expect(
      await screen.findByRole("button", { name: "Undo Delete B1 (+1 dependent) (Ctrl+Z)" }),
    ).toBeEnabled();
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("delete-preview", "delete-b1", "delete-undo");
    await waitFor(() => expect(beams()).toContain("B1"));
    const slabs = useProjectStore
      .getState()
      .opened?.project.elements.filter((e) => e.kind === "slab");
    expect(slabs?.map((e) => e.id)).toEqual(["S1"]);
  });
});

describe("size labels", () => {
  it("columns print the size below the label once zoomed in, beams after it; the toggle hides and is saved", async () => {
    const { container } = await openPlan("redo");
    // zoomed out a 230 mm column is under 40 px wide: names only (plan-label cleanup)
    expect(texts(container, "element-label")).toEqual(expect.arrayContaining(["C1", "B1 230×450"]));
    expect(texts(container, "element-size")).toEqual([]);
    const { scale, tx, ty } = useCanvasStore.getState().transform ?? { scale: 1, tx: 0, ty: 0 };
    act(() => useCanvasStore.getState().setTransform({ scale: scale * 5, tx, ty }));
    expect(texts(container, "element-size")).toEqual(["230×230", "230×230", "230×230"]);
    fireEvent.click(screen.getByRole("button", { name: "Show sizes" }));
    expect(texts(container, "element-size")).toEqual([]);
    expect(texts(container, "element-label")).toContain("B1");
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state: { showSizes?: boolean };
    };
    expect(saved.state.showSizes).toBe(false);
  });
});
