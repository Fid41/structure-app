// Foundation tool, footprints and foundation properties (spec 10 step 4b), against recorded
// engine responses (foundations-session.json). Every request is checked against the
// recorded one; every footprint and label drawn is the engine's.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  FOUNDATION_STEPS,
  RECORDED_PATH,
  installFoundationsReplay,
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
import {
  ALL_TAKEN_NOTICE,
  CHOOSE_SOIL_HINT,
  FOUNDATION_START_HINT,
  NO_SOIL_HINT,
  freeColumns,
  lowestStoreyHint,
  pickableSelection,
  selectAllNotice,
  soilChoice,
  toggled,
} from "./foundations";
import { elementAt, storeyPlans } from "./placement";
import type { ViewTransform } from "./transform";

const SIZE = { width: 1000, height: 600 };
// world (x, y) mm → screen (100 + 0.05 x, 500 − 0.05 y): C1 at A/1 (100, 500), C2 at B/1
// (400, 500), C3 at C/1 (700, 500); C4 at A/2 is on First only; W1 runs B/2 (400, 275) to
// C/2 (700, 275).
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

let engine: ReturnType<typeof installFoundationsReplay>;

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
  engine = installFoundationsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, FOUNDATION_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  act(() => useCanvasStore.getState().setTransform(T));
  return view;
}

const canvas = () => screen.getByRole("region", { name: "Canvas" });
const tools = () => screen.getByTestId("ribbon");
const toolStatus = () => screen.getByRole("status", { name: "Tool status" });
const place = () => within(tools()).getByRole("button", { name: "Place foundation" });
const properties = () => screen.getByRole("region", { name: "Properties" });

function click(x: number, y: number, shift = false): void {
  fireEvent.mouseMove(canvas(), { clientX: x, clientY: y });
  fireEvent.mouseDown(canvas(), { clientX: x, clientY: y, button: 0 });
  fireEvent.mouseUp(canvas(), { clientX: x, clientY: y, button: 0, shiftKey: shift });
}

const foundationTool = () => fireEvent.keyDown(window, { key: "F", shiftKey: true });
const ctrlA = () => fireEvent.keyDown(window, { key: "a", ctrlKey: true });

const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, FOUNDATION_STEPS);
    return [step.method, step.route, step.body];
  });

async function sends(...names: string[]): Promise<void> {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}

const footprints = (container: HTMLElement) => [
  ...container.querySelectorAll('[data-konva="Line"][data-name="footprint"]'),
];
const footprintIds = (container: HTMLElement) =>
  footprints(container).map((s) => s.getAttribute("data-id"));
const labels = (container: HTMLElement) =>
  [...container.querySelectorAll('[data-name="element-label"]')].map((l) => l.textContent);

function choose(name: string, value: string): void {
  fireEvent.change(within(tools()).getByRole("combobox", { name }), { target: { value } });
}

describe("foundation tool", () => {
  it("Shift+F picks it; off the lowest storey it says so and clicks do nothing", async () => {
    await openPlan("soil-add");
    foundationTool();
    expect(useEditorStore.getState().tool).toBe("foundation");
    // Shift+F does not zoom to fit (F alone does).
    expect(useCanvasStore.getState().transform).toEqual(T);
    expect(within(tools()).getByRole("button", { name: "Foundation" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(toolStatus()).toHaveTextContent(FOUNDATION_START_HINT);
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    expect(toolStatus()).toHaveTextContent(lowestStoreyHint("Ground"));
    click(100, 500);
    ctrlA();
    expect(useEditorStore.getState().foundationSupports).toEqual([]);
    expect(place()).toBeDisabled();
    expect(sent()).toEqual([]);
  });

  it("without a soil profile: the hint, no soil to choose, Place stays disabled", async () => {
    await openPlan("load");
    foundationTool();
    expect(toolStatus()).toHaveTextContent(NO_SOIL_HINT);
    const soil = within(tools()).getByRole("combobox", { name: "Soil profile" });
    expect(soil).toBeDisabled();
    expect(soil).toHaveTextContent("No soils");
    click(100, 500);
    expect(useEditorStore.getState().foundationSupports).toEqual(["C1"]);
    expect(place()).toBeDisabled();
    fireEvent.keyDown(window, { key: "Enter" });
    expect(sent()).toEqual([]);
  });

  it("F1 by hand, then Ctrl+A places pads under the other columns only (founder)", async () => {
    const { container } = await openPlan("soil-add");
    foundationTool();
    // The only soil is preselected.
    expect(within(tools()).getByRole("combobox", { name: "Soil profile" })).toHaveValue("SP1");
    click(100, 500); // C1
    expect(toolStatus()).toHaveTextContent("Selected: C1");
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("pad-c1");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1"]));
    expect(useEditorStore.getState().foundationSupports).toEqual([]);
    ctrlA(); // C4 is not on the lowest storey; C1 already has F1
    expect(useEditorStore.getState().foundationSupports).toEqual(["C2", "C3"]);
    expect(toolStatus()).toHaveTextContent("2 columns selected (1 already has a foundation)");
    fireEvent.click(place());
    await sends("pad-c1", "pads-rest");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1", "F2", "F3"]));
    expect(labels(container)).toContain("F2 pad (not sized)");
    ctrlA();
    expect(useEditorStore.getState().foundationSupports).toEqual([]);
    expect(toolStatus()).toHaveTextContent(ALL_TAKEN_NOTICE);
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("pad-c1", "pads-rest", "pads-rest-undo");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1"]));
  });

  it("Ctrl+A with no foundations picks every lowest-storey column; Esc clears, then leaves", async () => {
    await openPlan("soil-add");
    foundationTool();
    ctrlA();
    expect(useEditorStore.getState().foundationSupports).toEqual(["C1", "C2", "C3"]);
    expect(toolStatus()).toHaveTextContent("3 columns selected");
    click(400, 500); // C2 toggled off
    expect(useEditorStore.getState().foundationSupports).toEqual(["C1", "C3"]);
    expect(toolStatus()).toHaveTextContent("Selected: C1, C3");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useEditorStore.getState().foundationSupports).toEqual([]);
    expect(useEditorStore.getState().tool).toBe("foundation");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useEditorStore.getState().tool).toBe("select");
    expect(sent()).toEqual([]);
  });

  it("combined, pad and strip with a chosen soil; footprints drawn at the engine outlines", async () => {
    const { container } = await openPlan("soil-delete-clay");
    foundationTool();
    // Two soils and none chosen: Place waits for one.
    click(100, 500);
    click(400, 500);
    expect(place()).toBeDisabled();
    choose("Foundation type", "combined");
    choose("Soil profile", "SP1");
    fireEvent.click(place());
    await sends("combined-c1-c2");
    choose("Foundation type", "pad");
    click(700, 500); // C3
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("combined-c1-c2", "pad-c3");
    choose("Foundation type", "strip");
    choose("Soil profile", "SP2");
    click(550, 275); // W1
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("combined-c1-c2", "pad-c3", "strip-w1");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1", "F2", "F3"]));
    const outline = stateAfter("strip-w1", FOUNDATION_STEPS).view.foundations[0]?.outlines[0];
    const toScreen = (p: { x_mm: number; y_mm: number }) => [
      T.tx + T.scale * p.x_mm,
      T.ty - T.scale * p.y_mm,
    ];
    expect(JSON.parse(footprints(container)[0]?.getAttribute("data-points") ?? "[]")).toEqual(
      outline?.flatMap(toScreen),
    );
    expect(footprints(container)[0]).toHaveAttribute("data-dash", "[8,4]");
    expect(labels(container)).toEqual(
      expect.arrayContaining(["F1 combined (not sized)", "F2 pad (not sized)"]),
    );
    // F3's label beside the wall would cross W1 at this zoom: hidden, shown in full once
    // selected (plan-label cleanup)
    expect(labels(container).some((l) => l.startsWith("F3"))).toBe(false);
    act(() => {
      useEditorStore.getState().setTool("select"); // the Foundation tool shows its picks
      useSelectionStore.getState().select(["element:F3"]);
    });
    expect(labels(container)).toContain("F3 strip (not sized)");
  });

  it("a refused foundation: the engine's message goes to the Errors panel, the pick stays", async () => {
    await openPlan("strip-w1");
    foundationTool();
    choose("Foundation type", "combined");
    choose("Soil profile", "SP1");
    click(700, 500); // C3 alone
    fireEvent.keyDown(window, { key: "Enter" });
    await sends("combined-bad");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "F4: a combined footing sits under two columns (got 1: C3)",
      ]),
    );
    expect(useEditorStore.getState().foundationSupports).toEqual(["C3"]);
  });
});

describe("foundations with the select tool", () => {
  it("click a footprint: Properties edits type and soil for several, one undo", async () => {
    await openPlan("strip-w1");
    click(250, 515); // inside F1's footprint, clear of the columns
    click(700, 520, true); // inside F2 (pad under C3), clear of C3
    expect(within(properties()).getByText("2 elements")).toBeInTheDocument();
    expect(within(properties()).getByText("Foundation")).toBeInTheDocument();
    const soil = within(properties()).getByRole("combobox", { name: "Soil profile" });
    expect(soil).toHaveValue("SP1");
    fireEvent.change(soil, { target: { value: "SP2" } });
    await sends("props-soil-multi");
    click(700, 520); // F2 alone
    expect(within(properties()).getByText(/Supports: C3/)).toBeInTheDocument();
    fireEvent.change(within(properties()).getByRole("combobox", { name: "Foundation type" }), {
      target: { value: "combined" },
    });
    await sends("props-soil-multi", "props-type-bad");
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
        "F2: a combined footing sits under two columns (got 1: C3)",
      ]),
    );
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("props-soil-multi", "props-type-bad", "props-undo");
  });

  it("delete a foundation after the engine's preview; Ctrl+Z brings it back", async () => {
    const { container } = await openPlan("props-undo");
    click(550, 287); // inside F3's strip footprint, clear of the wall
    fireEvent.keyDown(window, { key: "Delete" });
    await sends("delete-preview");
    const dialog = await screen.findByRole("dialog", { name: "Delete F3?" });
    expect(dialog).toHaveTextContent("Deleted: F3 (foundation)");
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await sends("delete-preview", "delete-f3");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1", "F2"]));
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("delete-preview", "delete-f3", "delete-undo");
    await waitFor(() => expect(footprintIds(container)).toEqual(["F1", "F2", "F3"]));
  });
});

describe("helpers", () => {
  it("free columns come from the engine view; notices count them", () => {
    expect(freeColumns(stateAfter("pad-c1", FOUNDATION_STEPS).view)).toEqual({
      free: ["C2", "C3"],
      taken: 1,
    });
    expect(selectAllNotice(9, 3)).toBe("9 columns selected (3 already have foundations)");
    expect(selectAllNotice(1, 0)).toBe("1 column selected");
    expect(selectAllNotice(0, 4)).toBe(ALL_TAKEN_NOTICE);
  });

  it("footprints belong to the lowest storey; a column is picked over its footprint", () => {
    const view = stateAfter("strip-w1", FOUNDATION_STEPS).view;
    const ground = storeyPlans(view, "S1");
    expect(ground.foundations.map((f) => f.id)).toEqual(["F1", "F2", "F3"]);
    expect(storeyPlans(view, "S2").foundations).toEqual([]);
    expect(elementAt({ x_mm: 0, y_mm: 0 }, ground)).toBe("C1");
    expect(elementAt({ x_mm: 3000, y_mm: -300 }, ground)).toBe("F1");
    expect(elementAt({ x_mm: 3000, y_mm: -2000 }, ground)).toBeNull();
  });

  it("soil choice: the chosen one while it exists, else the only one", () => {
    const soils = stateAfter("soil-delete-clay", FOUNDATION_STEPS).view.soils;
    expect(soilChoice(soils, null)).toBeNull();
    expect(soilChoice(soils, "SP2")).toBe("SP2");
    expect(soilChoice(soils.slice(0, 1), null)).toBe("SP1");
    expect(soilChoice(soils.slice(0, 1), "SP9")).toBe("SP1");
    expect(toggled(["C1", "C2"], "C1")).toEqual(["C2"]);
    expect(toggled(["C1"], "C3")).toEqual(["C1", "C3"]);
  });
});

// Place foundation is a disabled button in some states: its reason must show on hover and be
// its accessible description, in every state (reported from the real app: no tooltip).
describe("Place foundation says why it is unavailable", () => {
  const reason = () => {
    const button = place();
    return document.getElementById(button.getAttribute("aria-describedby") ?? "")?.textContent;
  };

  it("no soil, off the lowest storey, nothing picked, no soil chosen among two", async () => {
    await openPlan("load"); // no soil yet
    foundationTool();
    expect(place()).toBeDisabled();
    expect(reason()).toBe(NO_SOIL_HINT);
    // the reason is on a focusable wrapper: the tooltip shows on hover or focus
    const wrapper = place().parentElement;
    expect(wrapper).toHaveAttribute("tabindex", "0");
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    expect(reason()).toBe(lowestStoreyHint("Ground"));
  });

  it("one soil: nothing picked says how to pick; Ctrl+A makes it available", async () => {
    await openPlan("soil-add");
    foundationTool();
    expect(reason()).toBe(FOUNDATION_START_HINT);
    ctrlA();
    expect(place()).toBeEnabled();
    expect(place()).not.toHaveAttribute("aria-describedby");
  });

  it("two soils and none chosen: the button and the status line say so", async () => {
    await openPlan("soil-add-sand");
    foundationTool();
    ctrlA();
    expect(useEditorStore.getState().foundationSupports).toEqual(["C1", "C2", "C3"]);
    expect(place()).toBeDisabled();
    expect(reason()).toBe(CHOOSE_SOIL_HINT);
    expect(toolStatus()).toHaveTextContent(`· ${CHOOSE_SOIL_HINT}`);
    fireEvent.change(within(tools()).getByRole("combobox", { name: "Soil profile" }), {
      target: { value: "SP2" },
    });
    expect(place()).toBeEnabled();
    expect(toolStatus()).not.toHaveTextContent(CHOOSE_SOIL_HINT);
  });
});

describe("columns selected before the Foundation tool", () => {
  it("start picked when they stand on the lowest storey (Shift+F and the ribbon)", async () => {
    await openPlan("soil-add");
    act(() => useSelectionStore.getState().select(["element:C2", "element:C4", "element:W1"]));
    foundationTool(); // C4 stands on the first floor only: not picked
    expect(useEditorStore.getState().foundationSupports).toEqual(["C2", "W1"]);
    expect(toolStatus()).toHaveTextContent("Selected: C2, W1");
    act(() => useEditorStore.getState().setTool("select"));
    act(() => useSelectionStore.getState().select(["element:C3"]));
    fireEvent.click(within(tools()).getByRole("button", { name: "Foundation" }));
    expect(useEditorStore.getState().foundationSupports).toEqual(["C3"]);
    expect(place()).toBeEnabled();
  });

  it("pickableSelection ignores other kinds and elements off the lowest storey", () => {
    const view = stateAfter("soil-add", FOUNDATION_STEPS).view;
    expect(
      pickableSelection(view, ["grid:G1", "element:C4", "element:C1", "storey:S1", "element:W1"]),
    ).toEqual(["C1", "W1"]);
    expect(pickableSelection(null, ["element:C1"])).toEqual([]);
  });
});
