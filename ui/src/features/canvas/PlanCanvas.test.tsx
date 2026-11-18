import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import { AppProviders } from "../../test/AppProviders";
import { renderCounts } from "../../test/konvaMock";
import { dummyBeams } from "../dev/canvasPerf";
import { useGridsStoreysStore, type GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { useCanvasStore } from "./canvasStore";
import { CursorReadout, coordinateText } from "./CursorReadout";
import { FIT_MARGIN_px, GRID_LINE_DASH_px } from "./gridShapes";
import { CANVAS_LAYERS, PlanCanvas } from "./PlanCanvas";
import { fitTo, screenToWorld, worldToScreen } from "./transform";

// Recorded engine views (engine/tests/api/test_ui_fixture_plan_view.py).
const GRIDS_MM = plan.grids_mm as GridsStoreysView;
const GRIDS_M = plan.grids_m as GridsStoreysView;
const EMPTY = plan.empty as GridsStoreysView;
const SIZE = { width: 1000, height: 600 };

// jsdom lays nothing out: give every element the canvas size.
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

beforeEach(() => {
  useCanvasStore.getState().reset();
  useGridsStoreysStore.setState({ view: GRIDS_MM });
});

function show(view: GridsStoreysView = GRIDS_MM) {
  useGridsStoreysStore.setState({ view });
  return render(
    <AppProviders>
      <PlanCanvas />
      <CursorReadout />
    </AppProviders>,
  );
}

const canvas = () => screen.getByRole("region", { name: "Canvas" });
const transform = () => {
  const t = useCanvasStore.getState().transform;
  if (t === null) throw new Error("no transform");
  return t;
};
const gridLines = (container: HTMLElement) => [
  ...container.querySelectorAll('[data-konva="Line"][data-name="grid-line"]'),
];
const points = (element: Element | undefined) =>
  JSON.parse(element?.getAttribute("data-points") ?? "[]") as number[];

describe("plan canvas", () => {
  it("stacks the five layers of spec 09 §2 in order", () => {
    const { container } = show();
    const layers = [...container.querySelectorAll('[data-konva="Layer"]')];
    expect(layers.map((l) => l.getAttribute("data-name"))).toEqual([...CANVAS_LAYERS]);
    expect(CANVAS_LAYERS).toEqual(["underlay", "grids", "elements", "selection", "annotations"]);
    const stage = container.querySelector('[data-konva="Stage"]');
    expect(stage?.getAttribute("data-width")).toBe("1000");
    expect(stage?.getAttribute("data-height")).toBe("600");
  });

  it("fits the plan on first view and draws the grids as dash-dot lines at the engine's points", () => {
    const { container } = show();
    const fit = fitTo(GRIDS_MM.plan_extent, SIZE, FIT_MARGIN_px);
    expect(transform()).toEqual(fit);
    const lines = gridLines(container);
    expect(lines).toHaveLength(10);
    const a = GRIDS_MM.grids[0]?.lines[0];
    if (a === undefined) throw new Error("fixture");
    const start = worldToScreen(fit, a.start);
    const end = worldToScreen(fit, a.end);
    expect(points(lines[0])).toEqual([start.x, start.y, end.x, end.y]);
    expect(JSON.parse(lines[0]?.getAttribute("data-dash") ?? "null")).toEqual(GRID_LINE_DASH_px);
    expect(lines[0]?.getAttribute("data-strokewidth")).toBe("1");
  });

  it("labels both ends of orthogonal and skewed lines and prints the engine's dimension text", () => {
    const { container } = show();
    const texts = [...container.querySelectorAll('[data-konva="Text"]')].map((t) => t.textContent);
    for (const label of ["A", "B", "C", "1", "2", "P", "Q", "R", "10", "11"]) {
      expect(texts.filter((t) => t === label)).toHaveLength(2);
    }
    expect(texts.filter((t) => t === "6000")).toHaveLength(2);
    expect(texts).toContain("12000");
    expect(texts).toContain("4500");
    expect(texts.filter((t) => t === "5000")).toHaveLength(2);
    expect(texts).toContain("10000");
    const skewed = [...container.querySelectorAll('[data-konva="Text"]')].find(
      (t) => t.textContent === "4000",
    );
    expect(skewed?.getAttribute("data-rotation")).toBe("60");
  });

  it("dimension text in an m project is the engine's m text", () => {
    const { container } = show(GRIDS_M);
    const texts = [...container.querySelectorAll('[data-konva="Text"]')].map((t) => t.textContent);
    expect(texts).toContain("6.000");
    expect(texts).toContain("12.000");
    expect(texts).not.toContain("6000");
  });

  it("zooms to the cursor with the wheel", () => {
    show();
    const before = transform();
    const at = { x: 300, y: 200 };
    const world = screenToWorld(before, at);
    fireEvent.wheel(canvas(), { deltaY: -100, clientX: at.x, clientY: at.y });
    const after = transform();
    expect(after.scale).toBeCloseTo(before.scale * 1.15, 12);
    expect(screenToWorld(after, at).x_mm).toBeCloseTo(world.x_mm, 6);
    expect(screenToWorld(after, at).y_mm).toBeCloseTo(world.y_mm, 6);
    fireEvent.wheel(canvas(), { deltaY: 100, clientX: at.x, clientY: at.y });
    expect(transform().scale).toBeCloseTo(before.scale, 12);
  });

  it("pans with the middle button", () => {
    show();
    const before = transform();
    fireEvent.mouseDown(canvas(), { button: 1, clientX: 100, clientY: 100 });
    fireEvent.mouseMove(window, { clientX: 130, clientY: 90 });
    fireEvent.mouseMove(window, { clientX: 140, clientY: 95 });
    fireEvent.mouseUp(window);
    expect(transform()).toEqual({ ...before, tx: before.tx + 40, ty: before.ty - 5 });
    fireEvent.mouseMove(window, { clientX: 300, clientY: 300 });
    expect(transform().tx).toBe(before.tx + 40); // released
  });

  it("pans with Space and a left drag, and not with a plain left drag", () => {
    show();
    const before = transform();
    fireEvent.mouseDown(canvas(), { button: 0, clientX: 100, clientY: 100 });
    fireEvent.mouseMove(window, { clientX: 150, clientY: 150 });
    fireEvent.mouseUp(window);
    expect(transform()).toEqual(before);

    fireEvent.keyDown(window, { code: "Space", key: " " });
    expect(canvas().className).toContain("cursor-grab");
    fireEvent.mouseDown(canvas(), { button: 0, clientX: 100, clientY: 100 });
    expect(canvas().className).toContain("cursor-grabbing");
    fireEvent.mouseMove(window, { clientX: 80, clientY: 120 });
    fireEvent.mouseUp(window);
    fireEvent.keyUp(window, { code: "Space", key: " " });
    expect(transform()).toEqual({ ...before, tx: before.tx - 20, ty: before.ty + 20 });
    expect(canvas().className).toContain("cursor-crosshair");
  });

  it("F zooms to fit after a pan or zoom, but not while typing", () => {
    show();
    const fit = transform();
    fireEvent.wheel(canvas(), { deltaY: -100, clientX: 10, clientY: 10 });
    expect(transform()).not.toEqual(fit);
    const input = document.createElement("input");
    document.body.append(input);
    fireEvent.keyDown(input, { key: "f" });
    expect(transform()).not.toEqual(fit);
    fireEvent.keyDown(window, { key: "F" });
    expect(transform()).toEqual(fit);
    input.remove();
  });

  it("follows the plan as grids load until the user pans or zooms", () => {
    show(EMPTY);
    expect(transform()).toEqual(fitTo(null, SIZE, FIT_MARGIN_px));
    act(() => useGridsStoreysStore.setState({ view: GRIDS_MM }));
    expect(transform()).toEqual(fitTo(GRIDS_MM.plan_extent, SIZE, FIT_MARGIN_px));
    fireEvent.wheel(canvas(), { deltaY: -100, clientX: 10, clientY: 10 });
    const zoomed = transform();
    act(() => useGridsStoreysStore.setState({ view: GRIDS_M }));
    expect(transform()).toEqual(zoomed);
  });

  it("draws in the theme grey and follows a theme change", async () => {
    const style = document.createElement("style");
    style.textContent =
      ':root { --token-text-muted: #5c6670; } [data-theme="dark"] { --token-text-muted: #9aa4ad; }';
    document.head.append(style);
    const { container } = show();
    expect(gridLines(container)[0]?.getAttribute("data-stroke")).toBe("#5c6670");
    // MutationObserver callbacks run as a microtask.
    await act(async () => {
      document.documentElement.dataset.theme = "dark";
      await Promise.resolve();
    });
    expect(gridLines(container)[0]?.getAttribute("data-stroke")).toBe("#9aa4ad");
    style.remove();
  });

  it("shows a hint and no lines without grids", () => {
    const { container } = show(EMPTY);
    expect(screen.getByText("No grid lines yet. Add them in Grids & Storeys.")).toBeInTheDocument();
    expect(gridLines(container)).toHaveLength(0);
  });

  it("describes its controls to assistive technology", () => {
    show();
    expect(canvas()).toHaveAccessibleDescription(
      /middle mouse button or Space and drag.*F zooms to fit/,
    );
  });
});

describe("cursor readout", () => {
  it("prints the cursor in the project unit and clears when the cursor leaves", () => {
    show();
    act(() => useCanvasStore.getState().setTransform({ scale: 0.1, tx: 0, ty: 0 }));
    fireEvent.mouseMove(canvas(), { clientX: 123, clientY: 50 });
    // x = 123 / 0.1 = 1230 mm, y = (0 - 50) / 0.1 = -500 mm
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent("x 1230 · y -500 mm");
    fireEvent.mouseLeave(canvas());
    expect(screen.queryByLabelText("Cursor position")).toBeNull();
  });

  it("uses the engine's factor and decimals in an m project", () => {
    show(GRIDS_M);
    act(() => useCanvasStore.getState().setTransform({ scale: 0.1, tx: 0, ty: 0 }));
    fireEvent.mouseMove(canvas(), { clientX: 123, clientY: 50 });
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent("x 1.230 · y -0.500 m");
  });

  it("never prints a negative zero", () => {
    const mm = GRIDS_MM.cursor;
    const m = GRIDS_M.cursor;
    expect(coordinateText(-0.3, mm)).toBe("0");
    expect(coordinateText(-0.0001, m)).toBe("0.000");
    expect(coordinateText(-0.6, mm)).toBe("-1");
  });
});

describe("snapping on the canvas", () => {
  // 0.05 px/mm with the origin at (100, 500) px: B/2 (6000, 4500) mm is at (400, 275) px.
  const T = { scale: 0.05, tx: 100, ty: 500 };
  const marker = (container: HTMLElement) =>
    container.querySelector('[data-konva="Group"][data-name="snap-marker"]');

  it("shows a square marker and its label at the intersection, and the snapped readout", () => {
    const { container } = show();
    act(() => useCanvasStore.getState().setTransform(T));
    fireEvent.mouseMove(canvas(), { clientX: 404, clientY: 272 });
    const group = marker(container);
    expect(group?.getAttribute("data-x")).toBe("400");
    expect(group?.getAttribute("data-y")).toBe("275");
    expect(group?.querySelector('[data-name="snap-intersection"]')).not.toBeNull();
    expect(group).toHaveTextContent("Intersection B/2");
    // The marker sits on the annotations layer.
    expect(group?.closest('[data-konva="Layer"]')?.getAttribute("data-name")).toBe("annotations");
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent(
      "x 6000 · y 4500 mm · Intersection B/2",
    );
  });

  it("an × marker on a grid line; nothing away from the grid", () => {
    const { container } = show();
    act(() => useCanvasStore.getState().setTransform(T));
    // (100 + 0.05 × 100, 500 − 0.05 × 2000) = 5 px right of line A at y 2000 mm.
    fireEvent.mouseMove(canvas(), { clientX: 105, clientY: 400 });
    expect(marker(container)?.querySelector('[data-name="snap-line"]')).not.toBeNull();
    expect(marker(container)).toHaveTextContent("On line A (G1)");
    fireEvent.mouseMove(canvas(), { clientX: 250, clientY: 400 }); // 3000, 2000 mm
    expect(marker(container)).toBeNull();
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent("x 3000 · y 2000 mm");
  });

  it("no snapping while panning; the marker goes when the cursor leaves", () => {
    const { container } = show();
    act(() => useCanvasStore.getState().setTransform(T));
    fireEvent.mouseMove(canvas(), { clientX: 404, clientY: 272 });
    expect(marker(container)).not.toBeNull();
    fireEvent.mouseDown(canvas(), { button: 1, clientX: 404, clientY: 272 });
    expect(marker(container)).toBeNull();
    fireEvent.mouseMove(canvas(), { clientX: 420, clientY: 280 });
    expect(useCanvasStore.getState().snap).toBeNull();
    fireEvent.mouseUp(window);
    // The drag panned 16 px right and 8 px down: B/2 is now at (416, 283).
    fireEvent.mouseMove(canvas(), { clientX: 418, clientY: 281 });
    expect(marker(container)?.getAttribute("data-x")).toBe("416");
    expect(marker(container)?.getAttribute("data-y")).toBe("283");
    fireEvent.mouseLeave(canvas());
    expect(marker(container)).toBeNull();
  });
});

describe("500 elements", () => {
  const beams = dummyBeams(500);

  it("draws the elements in one world group under the screen transform", () => {
    const { container } = render(
      <AppProviders>
        <PlanCanvas segments={beams} />
      </AppProviders>,
    );
    const world = container.querySelector('[data-konva="Group"][data-name="world"]');
    expect(world?.closest('[data-konva="Layer"]')?.getAttribute("data-name")).toBe("elements");
    const t = transform();
    expect(world?.getAttribute("data-x")).toBe(String(t.tx));
    expect(world?.getAttribute("data-y")).toBe(String(t.ty));
    expect(world?.getAttribute("data-scalex")).toBe(String(t.scale));
    expect(world?.getAttribute("data-scaley")).toBe(String(-t.scale));
    const lines = world?.querySelectorAll('[data-name="element-segment"]') ?? [];
    expect(lines).toHaveLength(500);
    // World mm, unchanged by the transform.
    expect(JSON.parse(lines[0]?.getAttribute("data-points") ?? "[]")).toEqual([0, 0, 3000, 0]);
  });

  it("panning and zooming move only the group: no element re-renders", () => {
    const { container } = render(
      <AppProviders>
        <PlanCanvas segments={beams} />
      </AppProviders>,
    );
    const before = transform();
    renderCounts.clear();
    fireEvent.mouseDown(canvas(), { button: 1, clientX: 100, clientY: 100 });
    for (let i = 1; i <= 30; i++) fireEvent.mouseMove(window, { clientX: 100 + i, clientY: 100 });
    fireEvent.mouseUp(window);
    fireEvent.wheel(canvas(), { deltaY: -100, clientX: 300, clientY: 200 });
    expect(transform()).not.toEqual(before);
    expect(renderCounts.get("world")).toBeGreaterThanOrEqual(31); // the group follows
    expect(renderCounts.get("element-segment") ?? 0).toBe(0); // the 500 beams do not
    const world = container.querySelector('[data-konva="Group"][data-name="world"]');
    expect(world?.getAttribute("data-x")).toBe(String(transform().tx));
  });

  it("element ends and middles snap", () => {
    render(
      <AppProviders>
        <PlanCanvas segments={beams} />
        <CursorReadout />
      </AppProviders>,
    );
    // Beam DB2 runs (3000, 0)-(6000, 0); its middle (4500, 0) at 0.05 px/mm, origin (100, 500)
    // is at (325, 500). No grid intersection or end is within 10 px of it (B/1 is 75 px away).
    act(() => useCanvasStore.getState().setTransform({ scale: 0.05, tx: 100, ty: 500 }));
    fireEvent.mouseMove(canvas(), { clientX: 326, clientY: 498 });
    expect(screen.getByLabelText("Cursor position")).toHaveTextContent(
      "x 4500 · y 0 mm · Midpoint DB2",
    );
  });
});
