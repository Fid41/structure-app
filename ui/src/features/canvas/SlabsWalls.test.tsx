// Slab and wall tools on the plan (spec 10 step 3b), against recorded engine responses
// (placement-session.json). Every request is checked against the recorded one; every
// outline, panel and label drawn is the engine's.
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
import { NO_PANEL_HINT } from "./placement";
import type { ViewTransform } from "./transform";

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
async function openPlan(from: string) {
  engine = installPlacementReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  // The project as the engine had it after `from` (the project fake opens an empty one).
  const { path, project, code_label, history } = stateAfter(from, PLACEMENT_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  act(() => useCanvasStore.getState().setTransform(T));
  return view;
}

const canvas = () => screen.getByRole("region", { name: "Canvas" });
const tools = () => screen.getByRole("toolbar", { name: "Elements tools" });
const properties = () => screen.getByRole("region", { name: "Properties" });
const readout = () => screen.getByLabelText("Cursor position");

function hover(x: number, y: number): void {
  fireEvent.mouseMove(canvas(), { clientX: x, clientY: y });
}

function click(x: number, y: number, shift = false): void {
  hover(x, y);
  fireEvent.mouseDown(canvas(), { clientX: x, clientY: y, button: 0 });
  fireEvent.mouseUp(canvas(), { clientX: x, clientY: y, button: 0, shiftKey: shift });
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

const lines = (container: HTMLElement, name: string) => [
  ...container.querySelectorAll(`[data-konva="Line"][data-name="${name}"]`),
];
const ids = (container: HTMLElement, name: string) =>
  lines(container, name).map((s) => s.getAttribute("data-id"));
const labels = (container: HTMLElement) =>
  [...container.querySelectorAll('[data-name="element-label"]')].map((l) => l.textContent);

describe("tools", () => {
  it("S and W pick the slab and wall tools; the wall options show with the wall tool only", async () => {
    await openPlan("load");
    fireEvent.keyDown(window, { key: "s" });
    expect(useEditorStore.getState().tool).toBe("slab");
    expect(within(tools()).getByRole("button", { name: "Slab" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(tools()).queryByRole("combobox", { name: "Wall to storey" })).toBeNull();
    fireEvent.keyDown(window, { key: "W" });
    expect(useEditorStore.getState().tool).toBe("wall");
    const to = within(tools()).getByRole("combobox", { name: "Wall to storey" });
    // Storeys at or above the shown one, top-down; the shown storey by default.
    expect([...to.querySelectorAll("option")].map((o) => o.textContent)).toEqual([
      "to First",
      "to Ground",
    ]);
    expect(to).toHaveValue("S1");
    expect(within(tools()).getByRole("checkbox", { name: "Core" })).not.toBeChecked();
  });
});

describe("wall tool", () => {
  it("clicks snapped points and Enter sends the wall; Backspace drops the last point", async () => {
    const { container } = await openPlan("props-undo");
    fireEvent.keyDown(window, { key: "w" });
    click(100, 500); // A/1
    click(250, 500); // a point on B1 (midpoint), then taken back
    hover(100, 300);
    expect(lines(container, "wall-preview")).toHaveLength(1);
    fireEvent.keyDown(window, { key: "Backspace" });
    expect(useEditorStore.getState().wallPoints).toHaveLength(1);
    click(100, 275); // A/2
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("wall-a");
    expect(useEditorStore.getState().wallPoints).toEqual([]);
    await waitFor(() => expect(ids(container, "wall")).toEqual(["W1"]));
  });

  it("a double-click finishes the wall; its second click adds no point", async () => {
    await openPlan("wall-a");
    fireEvent.keyDown(window, { key: "w" });
    click(400, 500); // B/1
    click(400, 275); // B/2
    click(400, 275); // the double-click's second click
    expect(useEditorStore.getState().wallPoints).toHaveLength(2);
    fireEvent.doubleClick(canvas(), { clientX: 400, clientY: 275 });
    await sends("wall-b");
  });

  it("one point is not a wall; Esc drops the points and keeps the tool", async () => {
    await openPlan("props-undo");
    fireEvent.keyDown(window, { key: "w" });
    click(100, 500);
    fireEvent.keyDown(window, { key: "Enter" });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useEditorStore.getState().wallPoints).toEqual([]);
    expect(useEditorStore.getState().tool).toBe("wall");
    expect(sent()).toEqual([]);
  });

  it("a core wall over two storeys: drawn with the engine's outlines and label", async () => {
    const { container } = await openPlan("cant-undo");
    fireEvent.keyDown(window, { key: "w" });
    fireEvent.change(within(tools()).getByRole("combobox", { name: "Wall to storey" }), {
      target: { value: "S2" },
    });
    fireEvent.click(within(tools()).getByRole("checkbox", { name: "Core" }));
    click(700, 275); // C/2
    click(400, 275); // B/2
    click(400, 500); // B/1
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("wall-core");
    await waitFor(() => expect(ids(container, "wall")).toEqual(["W1", "W1"]));
    const first = lines(container, "wall")[0];
    const outline = stateAfter("wall-core", PLACEMENT_STEPS).view.walls[0]?.outlines[0];
    expect(JSON.parse(first?.getAttribute("data-points") ?? "[]")).toEqual(
      outline?.flatMap((p) => [p.x_mm, p.y_mm]),
    );
    expect(labels(container)).toContain("W1 200 (core)");
  });
});

describe("slab tool", () => {
  it("highlights the panel under the cursor and places a slab by a point inside it", async () => {
    const { container } = await openPlan("wall-b");
    fireEvent.keyDown(window, { key: "s" });
    hover(550, 400); // bay B-C: no closed panel
    await waitFor(() => expect(readout()).toHaveTextContent(NO_PANEL_HINT));
    expect(lines(container, "panel-highlight")).toEqual([]);
    click(550, 400);
    hover(250, 400); // inside bay A-B
    await waitFor(() => expect(ids(container, "panel-highlight")).toEqual(["S1:1"]));
    expect(readout()).not.toHaveTextContent(NO_PANEL_HINT);
    click(250, 400); // world (3000, 2000)
    await sends("slab-on-b1");
    await waitFor(() => expect(ids(container, "slab")).toEqual(["S1"]));
    expect(labels(container)).toContain("S1 150 two-way");
    // The panel now has a slab: a hint names it and a click sends nothing.
    hover(260, 410);
    await waitFor(() => expect(readout()).toHaveTextContent("S1 already here"));
    click(260, 410);
    expect(sent()).toEqual(asRecorded("slab-on-b1"));
  });

  it("places the slab in the bay closed by the core wall", async () => {
    await openPlan("wall-core");
    fireEvent.keyDown(window, { key: "s" });
    click(550, 400); // world (9000, 2000)
    await sends("slab-bc");
  });
});

describe("properties of slabs and walls", () => {
  it("edits the slab type, a shared thickness, the core flag, and Ctrl+Z undoes", async () => {
    await openPlan("slab-bc");
    click(550, 400); // the slab (Select tool)
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:S1"]);
    await screen.findByRole("region", { name: "Properties" });
    expect(within(properties()).getByText("Slab")).toBeInTheDocument();
    const type = within(properties()).getByRole("combobox", { name: "Slab type" });
    expect(type).toHaveValue("two_way");
    fireEvent.change(type, { target: { value: "one_way" } });
    await sends("slab-type");
    await waitFor(() => expect(type).toHaveValue("one_way"));
    // A type that does not fit the panel: refused, the engine's message to the Errors panel.
    fireEvent.change(type, { target: { value: "irregular" } });
    await sends("slab-type", "slab-type-bad");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "S1: the panel is rectangular; choose one-way or two-way",
      ]),
    );
    expect(type).toHaveValue("one_way");
    // Slab + wall: only the shared field (thickness) shows.
    click(400, 400, true); // W1 on line B
    expect(within(properties()).getByText("2 elements")).toBeInTheDocument();
    expect(within(properties()).queryByRole("combobox", { name: "Slab type" })).toBeNull();
    const thickness = within(properties()).getByRole("textbox", { name: "Thickness" });
    expect(thickness).toHaveAttribute("placeholder", "—");
    fireEvent.change(thickness, { target: { value: "250" } });
    fireEvent.blur(thickness);
    await sends("slab-type", "slab-type-bad", "slab-wall-thickness");
    click(400, 400); // W1 alone
    const core = within(properties()).getByRole("checkbox", { name: /Core/ });
    expect(core).toBeChecked();
    fireEvent.click(core);
    await sends("slab-type", "slab-type-bad", "slab-wall-thickness", "wall-core-off");
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends(
      "slab-type",
      "slab-type-bad",
      "slab-wall-thickness",
      "wall-core-off",
      "slab-wall-undo",
    );
  });
});

describe("cantilever slabs (spec 10 step 3c)", () => {
  it("next to a beam outside every panel: hint, highlight, Tab, Enter sends the slab", async () => {
    const { container } = await openPlan("slab-wall-undo");
    fireEvent.keyDown(window, { key: "s" });
    hover(550, 505); // world (9000, -100): just below B2, outside the panel
    await waitFor(() => expect(readout()).toHaveTextContent("Tab: cantilever slab off B2"));
    expect(ids(container, "beam-highlight")).toEqual(["B2"]);
    expect(ids(container, "panel-highlight")).toEqual([]);
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever slab off B2/ });
    expect(box).toHaveFocus();
    fireEvent.change(box, { target: { value: "1500" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await sends("cant-slab");
    expect(screen.queryByRole("textbox", { name: /Cantilever slab off/ })).toBeNull();
    await waitFor(() => expect(ids(container, "slab")).toEqual(["S1", "S2"]));
    expect(labels(container)).toContain("S2 150 (cant.)");
  });

  it("a cantilever without a back slab is refused: the engine message goes to the Errors panel", async () => {
    await openPlan("slab-wall-undo");
    fireEvent.keyDown(window, { key: "s" });
    hover(250, 505); // world (3000, -100): below B1, no slab behind it
    await waitFor(() => expect(readout()).toHaveTextContent("Tab: cantilever slab off B1"));
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever slab off B1/ });
    fireEvent.change(box, { target: { value: "1500" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await sends("cant-slab-bad");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "S2 is a cantilever slab with no back slab across B1",
      ]),
    );
  });

  it("Tab away from beams does nothing; Esc closes the box without sending", async () => {
    await openPlan("slab-wall-undo");
    fireEvent.keyDown(window, { key: "s" });
    hover(550, 590); // world (9000, -1800): 90 px from B2
    fireEvent.keyDown(window, { key: "Tab" });
    expect(screen.queryByRole("textbox", { name: /Cantilever slab off/ })).toBeNull();
    hover(550, 505);
    fireEvent.keyDown(window, { key: "Tab" });
    const box = await screen.findByRole("textbox", { name: /Cantilever slab off B2/ });
    fireEvent.change(box, { target: { value: "x" } });
    fireEvent.keyDown(box, { key: "Enter" }); // not a number: nothing sent, box stays
    fireEvent.keyDown(box, { key: "Escape" });
    expect(screen.queryByRole("textbox", { name: /Cantilever slab off/ })).toBeNull();
    expect(sent()).toEqual([]);
  });

  it("Properties: cantilever kind and projection, shared thickness with a normal slab", async () => {
    await openPlan("cant-slab");
    click(550, 530); // S2: world (9000, -600)
    await screen.findByRole("region", { name: "Properties" });
    expect(within(properties()).getByText("Slab (cantilever)")).toBeInTheDocument();
    expect(within(properties()).queryByRole("combobox", { name: "Slab type" })).toBeNull();
    const projection = within(properties()).getByRole("textbox", {
      name: "Projection from the beam face",
    });
    expect(projection).toHaveValue("1500");
    fireEvent.change(projection, { target: { value: "1200" } });
    fireEvent.blur(projection);
    await sends("cant-slab-projection");
    click(550, 400); // S1
    click(550, 530, true); // + S2
    expect(within(properties()).getByText("2 elements")).toBeInTheDocument();
    expect(within(properties()).getByText("Slab")).toBeInTheDocument();
    expect(
      within(properties()).queryByRole("textbox", { name: "Projection from the beam face" }),
    ).toBeNull();
    const thickness = within(properties()).getByRole("textbox", { name: "Thickness" });
    fireEvent.change(thickness, { target: { value: "175" } });
    fireEvent.blur(thickness);
    await sends("cant-slab-projection", "cant-slab-thickness");
  });

  it("delete: the back slab warns, the beam lists the cantilever slab; Ctrl+Z", async () => {
    await openPlan("cant-slab-thickness");
    click(550, 400); // S1, behind the cantilever
    fireEvent.keyDown(window, { key: "Delete" });
    await sends("cant-slab-delete-preview");
    let dialog = await screen.findByRole("dialog", { name: "Delete S1?" });
    expect(dialog).toHaveTextContent(
      "Warning: S2 will become an unsupported cantilever slab (kept; fix it before analysis).",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    click(550, 500); // B2, which S2 hangs off
    fireEvent.keyDown(window, { key: "Delete" });
    await sends("cant-slab-delete-preview", "cant-slab-beam-preview");
    dialog = await screen.findByRole("dialog", { name: "Delete B2?" });
    expect(dialog).toHaveTextContent("Also deleted with them: S1 (slab), S2 (cantilever slab)");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("cant-slab-delete-preview", "cant-slab-beam-preview", "cant-slab-undo");
  });
});
