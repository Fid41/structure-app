// The underlay on the plan (spec 11 step 3a), against the recorded engine session
// (underlay-session.json): drawn from the engine's geometry and transform under the grids,
// cached and moved while panning, shown / hidden (U, ribbon, explorer eye), opacity and
// layers from the ribbon; every request equals the recorded one.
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
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { resetPlanGeometry } from "../underlay/planGeometryStore";
import { planMatrix } from "../underlay/planRender";
import { resetUnderlayStore, useUnderlayStore } from "../underlay/underlayStore";
import { useCanvasStore } from "./canvasStore";
import { openRibbonTab } from "../../test/tabs";

const SIZE = { width: 1000, height: 600 };

class FakePath {
  moveTo() {}
  lineTo() {}
  closePath() {}
}

/** What the plan drew on its cache canvases (jsdom cannot draw). */
const drawing = {
  canvases: [] as { width: number; height: number }[],
  strokes: 0,
  texts: [] as string[],
  transforms: [] as number[][],
};
function fakeContext(canvas: HTMLCanvasElement) {
  drawing.canvases.push({ width: canvas.width, height: canvas.height });
  return {
    lineWidth: 0,
    strokeStyle: "",
    font: "",
    fillStyle: "",
    textBaseline: "alphabetic",
    setTransform: (...args: number[]) => drawing.transforms.push(args),
    clearRect: () => undefined,
    stroke: () => {
      drawing.strokes += 1;
    },
    drawImage: () => undefined,
    fillText: (text: string) => drawing.texts.push(text),
  };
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
    value(this: HTMLCanvasElement) {
      return fakeContext(this);
    },
  });
});
afterAll(() => {
  if (saved.width) Object.defineProperty(HTMLElement.prototype, "clientWidth", saved.width);
  if (saved.height) Object.defineProperty(HTMLElement.prototype, "clientHeight", saved.height);
  if (saved.context)
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", saved.context);
});

let engine: ReturnType<typeof installUnderlayReplay>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  resetUnderlayStore();
  resetPlanGeometry();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  vi.stubGlobal("Path2D", FakePath);
  drawing.canvases = [];
  drawing.strokes = 0;
  drawing.texts = [];
  drawing.transforms = [];
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

/** The plan after the recorded "replace": Ground (U1) and First (U2) show nounits.dxf (D2)
 * at 60 %, layer Hidden off. */
async function openPlan(from = "replace") {
  engine = installUnderlayReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const result = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, UNDERLAY_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  await waitFor(() => expect(image(result.container)).not.toBeNull());
  return result;
}

const image = (container: HTMLElement) =>
  container.querySelector('[data-konva="Image"][data-name="underlay-image"]');
const num = (element: Element | null, name: string) =>
  Number(element?.getAttribute(`data-${name}`));
const sent = () =>
  engine.calls.filter((c) => c.path.includes("/underlays")).map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, UNDERLAY_STEPS);
    return [step.method, step.route, step.body];
  });
const tools = () => screen.getByTestId("ribbon");
const underlayGroup = () => within(tools()).getByRole("group", { name: "Underlay" });
const transform = () => {
  const t = useCanvasStore.getState().transform;
  if (t === null) throw new Error("no transform");
  return t;
};

describe("underlay on the plan", () => {
  it("is drawn under the grids from the engine's geometry and transform, locked", async () => {
    const { container } = await openPlan();
    const layer = container.querySelector('[data-konva="Layer"][data-name="underlay"]');
    expect(layer?.getAttribute("data-listening")).toBe("false");
    const shown = image(container);
    expect(layer?.contains(shown ?? null)).toBe(true);
    expect(shown?.getAttribute("data-listening")).toBe("false");
    expect(num(shown, "opacity")).toBeCloseTo(0.6, 9); // the engine's 60 %
    // the drawing was fetched once
    expect(sent()).toEqual(asRecorded("drawing-geometry"));
    // a cache the size of the plan on screen (× device pixel ratio 1), not the drawing
    expect(drawing.canvases.at(-1)).toEqual(SIZE);
    // visible layers with lines: A-DOOR, A-WALL (Hidden is off)
    expect(drawing.strokes).toBe(2);
    // at the engine's transform after the plan transform
    const u1 = useGridsStoreysStore.getState().view?.underlays[0];
    if (u1 === undefined) throw new Error("fixture");
    const m = planMatrix(transform(), u1.transform);
    expect(drawing.transforms).toContainEqual([m.a, m.b, m.c, m.d, m.e, m.f]);
    // "LIVING" (250 mm tall) is over 4 px at the fitted plan scale
    expect(transform().scale * 250).toBeGreaterThan(4);
    expect(drawing.texts).toEqual(["LIVING"]);
  });

  it("panning moves the cached image; it is rendered sharp after the gesture", async () => {
    const { container } = await openPlan();
    const before = image(container);
    const x0 = num(before, "x");
    const strokes = drawing.strokes;
    const t = transform();
    act(() => useCanvasStore.getState().setTransform({ ...t, tx: t.tx + 50 }));
    expect(num(image(container), "x")).toBeCloseTo(x0 + 50, 9);
    expect(drawing.strokes).toBe(strokes); // nothing redrawn yet
    await waitFor(() => expect(drawing.strokes).toBe(strokes + 2));
    expect(num(image(container), "x")).toBeCloseTo(0, 9); // new cache at the new view
  });

  it("switching storeys shows the other storey's underlay without fetching the drawing again", async () => {
    const { container } = await openPlan();
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    await waitFor(() => expect(image(container)).not.toBeNull());
    expect(sent()).toEqual(asRecorded("drawing-geometry"));
  });
});

describe("show, hide, opacity and layers from the plan", () => {
  it("U and the ribbon's Show toggle it; view settings sent as recorded", async () => {
    const { container } = await openPlan();
    const show = () => within(underlayGroup()).getByRole("button", { name: /^Show/ });
    expect(show()).toHaveAttribute("aria-pressed", "true");
    fireEvent.keyDown(window, { key: "u" });
    await waitFor(() => expect(image(container)).toBeNull());
    expect(show()).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(show());
    await waitFor(() => expect(image(container)).not.toBeNull());
    expect(sent()).toEqual(asRecorded("drawing-geometry", "hide", "show"));
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("a layer tick is sent at once; the ribbon opacity is sent when let go", async () => {
    await openPlan();
    fireEvent.keyDown(within(underlayGroup()).getByRole("button", { name: /^Layers \(4 of 5\)/ }), {
      key: "Enter",
    });
    const menu = await screen.findByRole("menu");
    const door = within(menu).getByRole("menuitemcheckbox", { name: /A-DOOR/ });
    expect(door).toHaveAttribute("aria-checked", "true");
    fireEvent.click(door);
    await waitFor(() => expect(sent()).toEqual(asRecorded("drawing-geometry", "layers")));
    fireEvent.keyDown(menu, { key: "Escape" });
    const slider = within(underlayGroup()).getByRole("slider");
    expect(slider).toHaveValue("60");
    fireEvent.change(slider, { target: { value: "70" } });
    expect(sent()).toEqual(asRecorded("drawing-geometry", "layers")); // not on every step
    fireEvent.pointerUp(slider);
    await waitFor(() =>
      expect(sent()).toEqual(asRecorded("drawing-geometry", "layers", "opacity")),
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("the ribbon has no Underlay group on a storey without one", async () => {
    await openPlan("import"); // only Ground has an underlay
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    expect(within(tools()).queryByRole("group", { name: "Underlay" })).toBeNull();
    fireEvent.keyDown(window, { key: "u" }); // nothing to toggle
    expect(sent().filter(([method]) => method !== "GET")).toEqual([]);
  });
});

describe("explorer", () => {
  it("lists the underlay under its storey: eye hides it, double-click opens its dialog", async () => {
    const { container } = await openPlan();
    act(() =>
      useGridsStoreysStore.setState({
        pendingExpanded: ["project", "grids", "storeys", "storey:S1"],
      }),
    );
    const tree = screen.getByRole("tree");
    const row = within(tree)
      .getAllByRole("treeitem")
      .find((r) => r.dataset.key === "storey:S1/underlay");
    if (row === undefined) throw new Error("no underlay row");
    expect(row).toHaveTextContent("nounits.dxf");
    expect(row).toHaveTextContent("60 %");
    expect(row).toHaveAttribute("aria-keyshortcuts", "V");
    fireEvent.click(within(row).getByRole("button", { name: "Hide underlay nounits.dxf" }));
    await waitFor(() => expect(image(container)).toBeNull());
    expect(sent()).toEqual(asRecorded("drawing-geometry", "hide"));
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    fireEvent.doubleClick(
      within(tree)
        .getAllByRole("treeitem")
        .find((r) => r.dataset.key === "storey:S1/underlay") ?? row,
    );
    expect(useEditorStore.getState().currentStoreyId).toBe("S1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["underlay:U1"]);
    expect(useUnderlayStore.getState().mode).toEqual({
      kind: "edit",
      underlayId: "U1",
      drawingId: "D2",
    });
    expect(screen.getByRole("dialog", { name: "Underlay on Ground" })).toBeInTheDocument();
  });
});

describe("snapping to the underlay while placing (step 3b)", () => {
  // Plan at 0.1 px/mm; the door line's end lies at world (7000, 5400) mm, off every grid.
  const T = { scale: 0.1, tx: 100, ty: 560 };
  const VERTEX = { x: 100 + 0.1 * 7000, y: 560 - 0.1 * 5400 }; // (800, 20) on screen

  async function placing() {
    const result = await openPlan();
    act(() => useCanvasStore.getState().setTransform(T));
    fireEvent.keyDown(window, { key: "c" }); // Column tool
    return result;
  }
  const canvas = () => screen.getByRole("region", { name: "Canvas" });
  const click = (x: number, y: number) => {
    fireEvent.mouseMove(canvas(), { clientX: x, clientY: y });
    fireEvent.mouseDown(canvas(), { clientX: x, clientY: y, button: 0 });
    fireEvent.mouseUp(canvas(), { clientX: x, clientY: y, button: 0 });
  };
  const commands = () => engine.calls.filter((c) => c.path === "/api/v1/commands");

  it("a column placed on an underlay vertex sends the world point (recorded)", async () => {
    const { container } = await placing();
    fireEvent.mouseMove(canvas(), { clientX: VERTEX.x + 3, clientY: VERTEX.y - 2 });
    await waitFor(() =>
      expect(container.querySelector('[data-name="snap-underlay-vertex"]')).not.toBeNull(),
    );
    expect(container.querySelector('[data-name="snap-label"]')).toHaveTextContent(
      "Underlay vertex (A-DOOR)",
    );
    click(VERTEX.x + 3, VERTEX.y - 2);
    await waitFor(() => expect(commands()).toHaveLength(1));
    const step = recorded("column-on-vertex", UNDERLAY_STEPS);
    expect(commands()[0]?.body).toEqual(step.body);
  });

  it("holding Alt suspends underlay snaps; nothing is placed", async () => {
    const { container } = await placing();
    fireEvent.keyDown(window, { key: "Alt" });
    expect(screen.getByText("Underlay snaps off (Alt)")).toBeInTheDocument();
    click(VERTEX.x + 3, VERTEX.y - 2);
    expect(container.querySelector('[data-name="snap-underlay-vertex"]')).toBeNull();
    expect(commands()).toEqual([]);
    fireEvent.keyUp(window, { key: "Alt" });
    expect(screen.queryByText("Underlay snaps off (Alt)")).toBeNull();
    fireEvent.mouseMove(canvas(), { clientX: VERTEX.x + 3, clientY: VERTEX.y - 2 });
    await waitFor(() =>
      expect(container.querySelector('[data-name="snap-underlay-vertex"]')).not.toBeNull(),
    );
  });

  it("the ribbon's Snap toggle turns underlay snapping off and is remembered", async () => {
    const { container } = await placing();
    openRibbonTab("Home");
    const snapButton = within(underlayGroup()).getByRole("button", { name: /^Snap/ });
    expect(snapButton).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(snapButton);
    expect(useLayoutStore.getState().underlaySnap).toBe(false);
    expect(JSON.parse(window.localStorage.getItem("ui.layout") ?? "{}").state.underlaySnap).toBe(
      false,
    );
    click(VERTEX.x + 3, VERTEX.y - 2);
    expect(container.querySelector('[data-name="snap-underlay-vertex"]')).toBeNull();
    expect(commands()).toEqual([]);
  });
});
