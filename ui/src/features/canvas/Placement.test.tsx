// Placing columns and beams on the plan (spec 10 step 2b), against recorded engine
// responses (placement-session.json). Every request is checked against the recorded one;
// every outline drawn is the engine's.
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
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useCanvasStore } from "./canvasStore";
import type { ViewTransform } from "./transform";
import { openRibbonTab } from "../../test/tabs";

const SIZE = { width: 1000, height: 600 };
// world (x, y) mm → screen (100 + 0.05 x, 500 − 0.05 y): A/1 (100, 500), B/1 (400, 500),
// C/1 (700, 500), A/2 (100, 275), B/2 (400, 275), C/2 (700, 275).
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

/** Open the recorded project as after step `from`, on the plan, at transform T. */
async function openPlan(from = "load") {
  engine = installPlacementReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  act(() => useCanvasStore.getState().setTransform(T));
  return view;
}

const canvas = () => screen.getByRole("region", { name: "Canvas" });
const tools = () => screen.getByTestId("ribbon");

function click(x: number, y: number, shift = false): void {
  fireEvent.mouseMove(canvas(), { clientX: x, clientY: y });
  fireEvent.mouseDown(canvas(), { clientX: x, clientY: y, button: 0 });
  fireEvent.mouseUp(canvas(), { clientX: x, clientY: y, button: 0, shiftKey: shift });
}

/** The engine requests sent since opening (method, route, body), GETs left out. */
const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, PLACEMENT_STEPS);
    return [step.method, step.route, step.body];
  });

async function sends(...names: string[]): Promise<void> {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}

const shapes = (container: HTMLElement, name: string) => [
  ...container.querySelectorAll(`[data-konva="Line"][data-name="${name}"]`),
];
const ids = (container: HTMLElement, name: string) =>
  shapes(container, name).map((s) => s.getAttribute("data-id"));
const labels = (container: HTMLElement) =>
  [...container.querySelectorAll('[data-name="element-label"]')].map((l) => l.textContent);

describe("plan tools", () => {
  it("C, B and Esc switch the tool; the toolbar shows it; keys are ignored while typing", async () => {
    await openPlan();
    const pressed = () =>
      within(tools())
        .getAllByRole("button")
        .filter((b) => b.getAttribute("aria-pressed") === "true")
        .map((b) => b.textContent);
    // The ribbon (spec 28): Home shows the plan toggles; a tool key shows its member tab.
    expect(pressed()).toEqual(["2D", "Show sizes"]);
    fireEvent.keyDown(window, { key: "c" });
    expect(useEditorStore.getState().tool).toBe("column");
    expect(pressed()).toEqual(["Column"]);
    fireEvent.keyDown(window, { key: "B" });
    expect(pressed()).toEqual(["Beam", "Chain beams"]);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useEditorStore.getState().tool).toBe("select");
    expect(pressed()).toEqual(["Select", "Chain beams"]);
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Storey" }), { key: "c" });
    expect(useEditorStore.getState().tool).toBe("select");
    openRibbonTab("Columns");
    fireEvent.click(within(tools()).getByRole("button", { name: "Column" }));
    expect(useEditorStore.getState().tool).toBe("column");
  });

  it("places a column at an intersection, on a grid line, spanning storeys as recorded", async () => {
    const { container } = await openPlan();
    fireEvent.keyDown(window, { key: "c" });
    click(102, 498); // near A/1
    await sends("column-a1");
    // The canvas draws the engine's outline (230 × 230 about A/1) and its label.
    const column = shapes(container, "column")[0];
    expect(JSON.parse(column?.getAttribute("data-points") ?? "[]")).toEqual([
      -115, -115, 115, -115, 115, 115, -115, 115,
    ]);
    expect(labels(container)).toEqual(["C1"]);
    act(() => useEditorStore.getState().setTool("column"));
    // The recorded spanning column is placed from the top-bar flow in step 2c; here the
    // engine's request for a click on line A at y 2000 mm.
    click(103, 400);
    await sends("column-a1", "column-on-a");
  });

  it("sends nothing without an accepted snap and says why in the status bar", async () => {
    await openPlan();
    fireEvent.keyDown(window, { key: "c" });
    fireEvent.mouseMove(canvas(), { clientX: 250, clientY: 400 }); // (3000, 2000): no snap
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent(
      "Snap to a grid point (intersection, grid line, beam end or underlay point)",
    );
    click(250, 400);
    await act(() => Promise.resolve());
    expect(sent()).toEqual([]);
  });

  it("draws a beam chain: each end starts the next beam; Esc ends the chain", async () => {
    const { container } = await openPlan("column-on-a");
    fireEvent.keyDown(window, { key: "b" });
    click(100, 500); // A/1
    expect(container.querySelector('[data-name="rubber-band"]')).not.toBeNull();
    click(400, 500); // B/1
    click(700, 500); // C/1
    click(700, 275); // C/2
    await sends("beam-a1-b1", "beam-b1-c1", "beam-c1-c2");
    fireEvent.keyDown(window, { key: "Escape" }); // drop the pending start (C/2)
    expect(useEditorStore.getState().beamStart).toBeNull();
    expect(useEditorStore.getState().tool).toBe("beam");
    click(100, 275); // A/2
    click(250, 275); // on line 2 at x 3000
    await sends("beam-a1-b1", "beam-b1-c1", "beam-c1-c2", "beam-a2-mid");
    fireEvent.keyDown(window, { key: "Escape" });
    click(251, 276); // the end of B4: an endpoint snap, sent as its node
    click(400, 275); // B/2
    await sends("beam-a1-b1", "beam-b1-c1", "beam-c1-c2", "beam-a2-mid", "beam-from-end");
    expect(ids(container, "beam")).toEqual(["B1", "B2", "B3", "B4", "B5"]);
  });

  it("chain off: one beam per two clicks; a refused beam goes to the Errors panel", async () => {
    await openPlan("beam-from-end");
    fireEvent.keyDown(window, { key: "b" });
    fireEvent.click(within(tools()).getByRole("button", { name: /^Chain beams/ }));
    expect(useEditorStore.getState().chain).toBe(false);
    click(400, 500); // B/1
    click(100, 500); // A/1: the same nodes as B1
    await sends("beam-duplicate");
    expect(useEditorStore.getState().beamStart).toBeNull();
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => [e.source, e.message])).toEqual([
        ["Editor", "B6 duplicates B1: same nodes N1-N4 on storey S1"],
      ]),
    );
  });

  it("each storey shows its beams and the columns spanning it", async () => {
    const { container } = await openPlan("beam-first");
    expect(ids(container, "beam")).toEqual(["B1", "B2", "B3", "B4", "B5"]);
    expect(ids(container, "column")).toEqual(["C1", "C2", "C3"]);
    fireEvent.change(screen.getByRole("combobox", { name: "Storey" }), {
      target: { value: "S2" },
    });
    expect(ids(container, "beam")).toEqual(["B6"]);
    expect(ids(container, "column")).toEqual(["C2"]); // C2 spans Ground and First
  });
});

describe("selection, rotate, undo and redo", () => {
  it("click selects, Shift+click adds and removes, empty space clears", async () => {
    const { container } = await openPlan("beam-first");
    expect(useLayoutStore.getState().ribbonTab).toBe("home");
    click(100, 500); // inside C1 (drawn on top of B1)
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1"]);
    // The contextual tab (spec 28): a member picked on the plan shows its tab.
    expect(useLayoutStore.getState().ribbonTab).toBe("columns");
    const c1 = shapes(container, "column")[0];
    const accent = getComputedStyle(document.documentElement)
      .getPropertyValue("--token-accent")
      .trim();
    expect(c1?.getAttribute("data-stroke") ?? "").toBe(accent);
    expect(c1?.getAttribute("data-strokewidth")).toBe("2");
    click(250, 500, true); // B1 middle, with Shift
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1", "element:B1"]);
    expect(useLayoutStore.getState().ribbonTab).toBe("beams");
    click(100, 500, true); // C1 again: removed
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:B1"]);
    click(550, 400); // empty
    expect(useSelectionStore.getState().selectedIds).toEqual([]);
  });

  it("R turns the selected column; Ctrl+Z and Ctrl+Y undo and redo with the engine's labels", async () => {
    await openPlan("beam-first");
    click(100, 500);
    fireEvent.keyDown(window, { key: "r" });
    await sends("rotate-c1");
    const undo = await screen.findByRole("button", { name: "Undo Rotate C1 90° (Ctrl+Z)" });
    expect(undo).toBeEnabled();
    expect(screen.getByRole("button", { name: "Nothing to redo" })).toBeDisabled();
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("rotate-c1", "undo");
    expect(
      await screen.findByRole("button", { name: "Redo Rotate C1 90° (Ctrl+Y)" }),
    ).toBeEnabled();
    fireEvent.keyDown(window, { key: "y", ctrlKey: true });
    await sends("rotate-c1", "undo", "redo");
    const columns = useGridsStoreysStore.getState().view?.columns ?? [];
    expect(columns.find((c) => c.id === "C1")?.angle_deg).toBe(90);
  });

  it("after opening there is nothing to undo: buttons disabled, Ctrl+Z sends nothing", async () => {
    await openPlan("rotate-c1");
    expect(screen.getByRole("button", { name: "Nothing to undo" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Nothing to redo" })).toBeDisabled();
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await act(() => Promise.resolve());
    expect(sent()).toEqual([]);
  });

  it("the Undo button sends undo", async () => {
    await openPlan("beam-first");
    click(100, 500);
    fireEvent.keyDown(window, { key: "r" });
    fireEvent.click(await screen.findByRole("button", { name: "Undo Rotate C1 90° (Ctrl+Z)" }));
    await sends("rotate-c1", "undo");
    expect(stateAfter("undo", PLACEMENT_STEPS).history.redo_label).toBe("Rotate C1 90°");
  });
});

describe("cantilevers (step 2d)", () => {
  beforeEach(() => useEditorStore.getState().setChain(true)); // reset() keeps the toggle
  // From C/2 (700, 275) up line C: the cursor at (700, 240) snaps to line C at
  // (12000, 5200) mm, a line C/2 also lies on, so the free end runs along it.
  async function placeCantilever(container: HTMLElement) {
    fireEvent.keyDown(window, { key: "b" });
    click(701, 276); // C/2
    fireEvent.mouseMove(canvas(), { clientX: 700, clientY: 240 });
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever length/ });
    expect(box).toHaveFocus();
    expect(within(canvas()).getByTestId("unit-suffix")).toHaveTextContent("mm");
    fireEvent.change(box, { target: { value: "1500" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await sends("cant-c2");
    // Chain: the next beam starts at the tip, once the engine has answered.
    await waitFor(() =>
      expect(useEditorStore.getState().beamStart?.point).toEqual({ x_mm: 12000, y_mm: 6000 }),
    );
    return container;
  }

  it("Tab types a length; the engine places the tip; marker and (cant.) label drawn", async () => {
    const { container } = await openPlan("walls-delete");
    await placeCantilever(container);
    const marker = container.querySelector('[data-konva="Circle"][data-name="free-end"]');
    // Tip (12000, 6000) mm → screen (700, 200)
    expect([marker?.getAttribute("data-x"), marker?.getAttribute("data-y")]).toEqual([
      "700",
      "200",
    ]);
    // 1.5 m is 75 px here: too short for the full label, which shows only when selected
    // (plan-label cleanup: no label longer than its member's room)
    expect(labels(container)).toContain("B7");
    act(() => useSelectionStore.getState().select(["element:B7"]));
    expect(labels(container)).toContain("B7 230×450 (cant.)");
    expect(screen.queryByRole("textbox", { name: /Cantilever length/ })).toBeNull();
    openRibbonTab("Home");
    fireEvent.click(within(tools()).getByRole("button", { name: "Show sizes" }));
    expect(labels(container)).toContain("B7 (cant.)");
  });

  it("nothing is sent for text that is not a length; Esc closes the box and keeps the start", async () => {
    await openPlan("walls-delete");
    fireEvent.keyDown(window, { key: "b" });
    click(701, 276);
    fireEvent.mouseMove(canvas(), { clientX: 700, clientY: 240 });
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever length/ });
    for (const text of ["", "abc", "0", "-5", "1,5"]) {
      fireEvent.change(box, { target: { value: text } });
      fireEvent.keyDown(box, { key: "Enter" });
    }
    fireEvent.keyDown(box, { key: "Escape" });
    expect(screen.queryByRole("textbox", { name: /Cantilever length/ })).toBeNull();
    expect(useEditorStore.getState().beamStart).not.toBeNull();
    expect(sent()).toEqual([]);
  });

  it("Tab does nothing before a beam start", async () => {
    await openPlan("walls-delete");
    fireEvent.keyDown(window, { key: "b" });
    fireEvent.keyDown(window, { key: "Tab" });
    expect(screen.queryByRole("textbox", { name: /Cantilever length/ })).toBeNull();
  });

  it("a lone cantilever is refused: the engine message goes to the Errors panel", async () => {
    const { container } = await openPlan("walls-delete");
    await placeCantilever(container);
    fireEvent.keyDown(window, { key: "Escape" }); // drop the chained start
    click(401, 276); // B/2: B5 ends here along line 2; up line B is perpendicular
    fireEvent.mouseMove(canvas(), { clientX: 400, clientY: 240 });
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever length/ });
    fireEvent.change(box, { target: { value: "1000" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await sends("cant-c2", "cant-lone");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "B8 is a cantilever with no back span or moment support",
      ]),
    );
  });

  it("Properties says Beam (cantilever); deleting its back span warns; Ctrl+Z undoes it", async () => {
    const { container } = await openPlan("walls-delete");
    await placeCantilever(container);
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.keyDown(window, { key: "Escape" }); // Select tool
    click(700, 220); // on B7
    const panel = await screen.findByRole("region", { name: "Properties" });
    expect(within(panel).getByText("Beam (cantilever)")).toBeInTheDocument();
    click(700, 400); // B3, the back span
    expect(await within(panel).findByText("Beam")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Delete" });
    const dialog = await screen.findByRole("dialog", { name: "Delete B3?" });
    expect(
      within(dialog).getByText(
        "Warning: B7 will become an unsupported cantilever (kept; fix it before analysis).",
      ),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("cant-c2", "cant-delete-preview", "cant-undo");
    await waitFor(() => expect(labels(container)).not.toContain("B7 230×450 (cant.)"));
  });
});
