// The Drawings tab (spec 26 step 2, unit 6.4a-2), against the recorded engine session
// (drawings-session.json): the designed one-bay frame on pads; the list, a beam, the slab plan,
// a pad; B1 deepened (out of date); a beam B5 without a design continuing B1's line (that
// drawing gives the engine's reason; the others open with provisional marks).
// Konva is the test stand-in (test/konvaMock.tsx): nodes are divs with their drawing props.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import type { components } from "../../api/generated/schema";
import { AppProviders } from "../../test/AppProviders";
import {
  DRAWINGS_STEPS,
  RECORDED_PATH,
  installDrawingsReplay,
  recorded,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
import { fitTo, groupTransform } from "../canvas/transform";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useDrawingsStore, type Drawing, type DrawingList } from "./drawingsStore";
import { DrawingSheet } from "./DrawingSheet";
import { isLabel, layoutSheet } from "./sheetLayout";

type ModelResponse = components["schemas"]["ModelResponse"];
const WAIT = { timeout: 4000 };
const SIZE = { width: 1000, height: 600 };
const drawingOf = (name: string) => recorded(name, DRAWINGS_STEPS).response as Drawing;
const listOf = (name: string) => recorded(name, DRAWINGS_STEPS).response as DrawingList;

// jsdom lays nothing out: give every element the sheet's size.
const descriptors = {
  clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
};
let style: HTMLStyleElement;
const css = readFileSync(join(import.meta.dirname, "..", "..", "index.css"), "utf8");
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => SIZE.width,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => SIZE.height,
  });
  style = document.createElement("style");
  // the real theme tokens: the rule blocks of :root and the themes (jsdom skips Tailwind's)
  style.textContent = (
    css.replace(/\/\*[\s\S]*?\*\//g, "").match(/[^{}@;]*(?::root|\[data-theme)[^{}]*\{[^{}]*\}/g) ??
    []
  ).join("\n");
  document.head.append(style);
});
afterAll(() => {
  style.remove();
  for (const [name, d] of Object.entries(descriptors))
    if (d) Object.defineProperty(HTMLElement.prototype, name, d);
});

beforeEach(() => {
  useLayoutStore.setState({ ...LAYOUT_DEFAULTS });
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useAnalysisStore.getState().reset();
  useSelectionStore.getState().clear();
  useDrawingsStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  document.documentElement.removeAttribute("data-theme");
  uninstallFakeProjectEngine();
});

function modelAfter(from: string): ModelResponse {
  const upTo = DRAWINGS_STEPS.findIndex((s) => s.name === from);
  const models = DRAWINGS_STEPS.slice(0, upTo + 1)
    .map((s) => s.response as Partial<ModelResponse>)
    .filter((r): r is ModelResponse => r.project !== undefined && r.history !== undefined);
  const last = models.at(-1);
  if (last === undefined) throw new Error(`no model response by ${from}`);
  return last;
}

/** The project as recorded after step `from`, on the Drawings tab. */
let replay: ReturnType<typeof installDrawingsReplay>;
async function openAt(from: string) {
  replay = installDrawingsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  const { path, project, code_label, history } = modelAfter(from);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  openTab("Drawings");
  return view;
}

const page = () => screen.getByRole("region", { name: "Member drawings" });
const nav = () => within(page()).getByRole("navigation", { name: "Drawings" });
/** The right dock's Drawing tab: the drawing's edits, notes, title block and bar key. */
const dock = () => screen.getByRole("tabpanel", { name: "Drawing" });
const sheet = () => within(page()).getByRole("img", { name: /^Drawing / });
const nodes = (selector: string) => [...sheet().querySelectorAll<HTMLElement>(selector)];
const json = (e: HTMLElement, key: string): unknown => JSON.parse(e.dataset[key] ?? "null");

describe("the Drawings tab", () => {
  it("lists the engine's drawings by kind and opens the first, fitted to the window", async () => {
    await openAt("view-after-design");
    const beam = drawingOf("drawing-beam");
    await waitFor(() => expect(sheet()).toHaveAccessibleName(`Drawing ${beam.title}`), WAIT);
    for (const d of listOf("drawings").drawings)
      expect(within(nav()).getByRole("button", { name: d.title })).toBeInTheDocument();
    expect(within(nav()).getByRole("button", { name: beam.title })).toHaveAttribute(
      "aria-current",
      "true",
    );
    const fitted = groupTransform(fitTo(layoutSheet(beam).paper, SIZE, 16));
    const paper = nodes('[data-name="sheet-paper"]')[0];
    if (!paper) throw new Error("no sheet");
    expect([
      json(paper, "x"),
      json(paper, "y"),
      json(paper, "scalex"),
      json(paper, "scaley"),
    ]).toEqual([fitted.x, fitted.y, fitted.scaleX, fitted.scaleY]);
    for (const v of beam.views) expect(sheet()).toHaveTextContent(`${v.title} 1:${v.scale}`);
    for (const n of beam.notes) expect(dock()).toHaveTextContent(n);
    expect(page()).toHaveTextContent(listOf("drawings").code_label);
  });

  it("draws the sheet black on white in the dark theme too", async () => {
    document.documentElement.dataset.theme = "dark";
    await openAt("view-after-design");
    await waitFor(() => expect(nodes('[data-konva="Line"]').length).toBeGreaterThan(0), WAIT);
    const rect = nodes('[data-konva="Rect"]')[0];
    expect(rect?.dataset.fill).toBe("#ffffff");
    const strokes = new Set(nodes('[data-konva="Line"]').map((e) => e.dataset.stroke));
    expect(strokes).toEqual(new Set(["#000000"]));
    const fills = new Set(nodes('[data-konva="Text"]').map((e) => e.dataset.fill));
    expect(fills).toEqual(new Set(["#000000"]));
  });

  it("only the labels hit-test; a click picks one and names it", async () => {
    await openAt("view-after-design");
    const beam = drawingOf("drawing-beam");
    await waitFor(() => expect(nodes('[data-konva="Text"]').length).toBeGreaterThan(0), WAIT);
    const sheetLayer = nodes('[data-konva="Layer"][data-name="sheet"]')[0];
    expect(sheetLayer?.dataset.listening).toBe("false");
    const listening = nodes('[data-konva="Text"][data-listening="true"]').map((e) => e.dataset.id);
    const labels = beam.views.flatMap((v) => v.items.filter(isLabel).map((i) => i.id));
    expect(listening).toEqual(labels);
    for (const kind of ["Line", "Circle", "Rect"])
      for (const e of nodes(`[data-konva="${kind}"]`)) expect(e.dataset.listening).toBe("false");
    const first = beam.views[0]?.items.find(isLabel);
    if (first?.type !== "text") throw new Error("no label");
    const node = nodes(`[data-id="${first.id}"]`)[0];
    if (!node) throw new Error("label not drawn");
    fireEvent.click(node);
    expect(within(dock()).getByLabelText("Picked label")).toHaveTextContent(first.text);
    expect(nodes(`[data-id="${first.id}"]`)[0]?.dataset.fill).not.toBe("#000000");
  });

  it("a list row opens its drawing and selects its members everywhere", async () => {
    await openAt("view-after-design");
    const slab = drawingOf("drawing-slab");
    await waitFor(
      () => expect(within(nav()).getAllByRole("button").length).toBeGreaterThan(1),
      WAIT,
    );
    fireEvent.click(within(nav()).getByRole("button", { name: slab.title }));
    await waitFor(() => expect(sheet()).toHaveAccessibleName(`Drawing ${slab.title}`), WAIT);
    expect(useSelectionStore.getState().selectedIds).toEqual(
      slab.members.map((m) => `element:${m}`),
    );
    expect(within(nav()).getByRole("button", { name: slab.title })).toHaveClass("bg-selection");
  });

  it("an out-of-date drawing says so in the list and over the sheet", async () => {
    await openAt("deepen-b1");
    await waitFor(() => expect(page()).toHaveTextContent("OUT OF DATE"), WAIT);
    const stale = listOf("drawings-stale").drawings.filter((d) => d.out_of_date);
    expect(stale.map((d) => d.id)).toContain("beam:B1");
    for (const d of stale)
      expect(
        within(nav()).getByRole("button", {
          name: new RegExp(`^${d.title.replace(/[()]/g, "\\$&")}`),
        }),
      ).toHaveTextContent("Out of date");
    expect(drawingOf("beam-stale").out_of_date).toBe(true);
  });

  it("a drawing with an undesigned member gives the reason; the others open provisional", async () => {
    await openAt("add-b5");
    const heads = listOf("drawings-partial").drawings;
    const refused = heads.find((d) => d.id === "beam:B1+B5");
    if (!refused) throw new Error("B1's line not listed");
    const reason = (recorded("drawing-refused", DRAWINGS_STEPS).response as { detail: string })
      .detail;
    expect(refused.reason).toBe(reason);
    await waitFor(
      () => expect(within(nav()).getAllByRole("listitem").length).toBe(heads.length),
      WAIT,
    );
    const row = within(nav()).getByRole("button", {
      name: new RegExp(`^${refused.title.replace(/[()+]/g, "\\$&")}`),
    });
    expect(row).toHaveTextContent("Not available");
    fireEvent.click(row);
    await waitFor(() => expect(page()).toHaveTextContent(`Drawing not available: ${reason}`), WAIT);
    expect(within(page()).queryByRole("img")).toBeNull();
    const other = drawingOf("drawing-provisional");
    fireEvent.click(
      within(nav()).getByRole("button", {
        name: new RegExp(`^${other.title.replace(/[()+]/g, "\\$&")}`),
      }),
    );
    await waitFor(() => expect(sheet()).toHaveAccessibleName(`Drawing ${other.title}`), WAIT);
    expect(page()).toHaveTextContent("PROVISIONAL MARKS");
    expect(page()).not.toHaveTextContent("not available");
  });

  it("puts every text on the engine's baseline from the PDF font's ascent and descent", async () => {
    await openAt("view-after-design");
    const beam = drawingOf("drawing-beam");
    await waitFor(() => expect(nodes('[data-konva="Text"]').length).toBeGreaterThan(0), WAIT);
    for (const item of beam.views.flatMap((v) => v.items)) {
      if (item.type !== "text") continue;
      const node = nodes(`[data-id="${item.id}"]`)[0];
      if (!node) throw new Error(`${item.id} not drawn`);
      // Konva (lineHeight 1): baseline (ascent − descent)/2 + size/2 below the text's top
      expect(json(node, "offsety")).toBeCloseTo(
        (item.ascent_mm - item.descent_mm) / 2 + item.height_mm / 2,
        9,
      );
      expect(node.dataset.fontfamily).toMatch(/^"Inter Variable"/);
    }
  });

  it("draws a label the engine could only place clashing in the fail colour", () => {
    const beam = drawingOf("drawing-beam");
    const label = beam.views[0]?.items.find(isLabel);
    if (label?.type !== "text") throw new Error("no label");
    const clashing: Drawing = {
      ...beam,
      views: beam.views.map((v) => ({
        ...v,
        items: v.items.map((i) => (i.id === label.id ? { ...label, clash: true } : i)),
      })),
    };
    render(
      <DrawingSheet
        drawing={clashing}
        label={null}
        onPick={() => undefined}
        onMove={() => Promise.resolve(true)}
      />,
      {
        wrapper: AppProviders,
      },
    );
    const fills = (id: string) =>
      [...document.querySelectorAll<HTMLElement>(`[data-id="${id}"]`)].map((e) => e.dataset.fill);
    expect(fills(label.id)).toEqual(["#c0392b"]); // --token-status-fail
    const other = beam.views[0]?.items.filter(isLabel).find((i) => i.id !== label.id);
    if (other) expect(fills(other.id)).toEqual(["#000000"]);
  });

  it("the Drawings ribbon's Member drawings is live and shows the page", async () => {
    await openAt("view-after-design");
    act(() => useLayoutStore.getState().setMainView("reports"));
    act(() => useLayoutStore.setState({ mainView: "drawings" }));
    const tools = screen.getByRole("toolbar", { name: "Drawings tools" });
    const button = within(tools).getByRole("button", { name: /Member drawings/ });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(useLayoutStore.getState().mainView).toBe("drawings");
  });
});

// Unit 6.4b-2: moving labels and dimension figures, reset, notes and the title block, against
// the recorded edits (move-label … set-company); every request equals the recorded one.
const BEAM = "drawing-beam";

/** Screen point of a paper point in the beam's elevation, on the fitted sheet. */
function screenAt(x: number, y: number) {
  const beam = drawingOf(BEAM);
  const layout = layoutSheet(beam);
  const t = fitTo(layout.paper, SIZE, 16);
  const view = layout.views.find((v) => v.view.id === "elevation");
  if (!view) throw new Error("no elevation");
  return { clientX: t.tx + t.scale * (x + view.dx), clientY: t.ty - t.scale * (y + view.dy), t };
}

function drag(from: { clientX: number; clientY: number }, dx_mm: number, dy_mm: number) {
  const { t } = screenAt(0, 0);
  const to = { clientX: from.clientX + dx_mm * t.scale, clientY: from.clientY - dy_mm * t.scale };
  fireEvent.mouseDown(sheet(), from);
  fireEvent.mouseMove(sheet(), { clientX: (from.clientX + to.clientX) / 2, clientY: to.clientY });
  fireEvent.mouseMove(sheet(), to);
  fireEvent.mouseUp(sheet(), to);
}

/** The commands sent (the model check on open is not one). */
const commands = () => replay.edits().filter((c) => c.path === "/api/v1/commands");
function nodeOf(id: string, root: ParentNode = sheet()): HTMLElement {
  const node = root.querySelector<HTMLElement>(`[data-id="${id}"]`);
  if (!node) throw new Error(`no ${id}`);
  return node;
}
const itemNode = (id: string) => nodes(`[data-id="${id}"]`)[0];
const failInk = () =>
  getComputedStyle(document.documentElement).getPropertyValue("--token-status-fail").trim();

describe("editing a drawing (6.4b-2)", () => {
  it("a dragged label is moved by one command; a clash shows red and in the warnings; reset", async () => {
    await openAt("drawing-pad");
    await waitFor(() => expect(itemNode("label:span1:bottom:1")).toBeDefined(), WAIT);
    drag(screenAt(28, -26), 0, -3);
    await waitFor(() => expect(commands().length).toBe(1), WAIT);
    expect(commands()[0]?.body).toEqual(recorded("move-label", DRAWINGS_STEPS).body);
    await waitFor(() => expect(dock()).toHaveTextContent("2Y12-B01: moved where it clashes"), WAIT);
    const label = itemNode("label:span1:bottom:1");
    expect(label && json(label, "y")).toBe(-30);
    expect(label?.dataset.fill).toBe(failInk());
    // a click picks it: its full label and Reset position
    fireEvent.mouseDown(sheet(), screenAt(28, -29));
    fireEvent.mouseUp(sheet(), screenAt(28, -29));
    fireEvent.click(await within(dock()).findByRole("button", { name: "Reset position" }));
    await waitFor(() => expect(commands().length).toBe(2), WAIT);
    expect(commands()[1]?.body).toEqual(recorded("reset-label", DRAWINGS_STEPS).body);
    await waitFor(() => expect(json(nodeOf("label:span1:bottom:1"), "y")).toBe(-27), WAIT);
  });

  it("a dragged dimension figure moves its line and figure; its value is not editable", async () => {
    await openAt("move-label-beam");
    await waitFor(() => expect(itemNode("label:span1:bottom:1")).toBeDefined(), WAIT);
    drag(screenAt(25, -39), 6, -2);
    await waitFor(() => expect(commands().length).toBe(1), WAIT);
    expect(commands()[0]?.body).toEqual(recorded("move-dimension", DRAWINGS_STEPS).body);
    await waitFor(() => {
      const figure = nodes('[data-konva="Text"]').find((n) => n.textContent === "2500");
      expect(figure && [json(figure, "x"), json(figure, "y")]).toEqual([31, -41]);
    }, WAIT);
    expect(within(dock()).queryByRole("textbox", { name: /2500/ })).toBeNull();
  });

  it("notes and title block fields send their commands", async () => {
    await openAt("move-dimension-beam");
    const notes = await within(dock()).findByRole("region", { name: "Notes" }, WAIT);
    fireEvent.change(within(notes).getByLabelText("New note"), {
      target: { value: "Laps as BS 8666" },
    });
    fireEvent.click(within(notes).getByRole("button", { name: "Add note" }));
    const note = await within(notes).findByLabelText("Note N1", {}, WAIT);
    fireEvent.change(note, { target: { value: "Laps to BS 8666" } });
    fireEvent.blur(note);
    await waitFor(() => expect(commands().length).toBe(2), WAIT);
    fireEvent.click(within(notes).getByRole("button", { name: "Delete note N1" }));
    await waitFor(() => expect(within(notes).queryByLabelText("Note N1")).toBeNull(), WAIT);
    const block = within(dock()).getByRole("region", { name: "Title block" });
    expect(within(block).getByLabelText("Title")).toHaveValue(drawingOf(BEAM).title);
    const number = within(block).getByLabelText("Drawing no.");
    fireEvent.change(number, { target: { value: "S-101" } });
    fireEvent.blur(number);
    await waitFor(() => expect(commands().length).toBe(4), WAIT);
    const company = within(block).getByLabelText("Company");
    fireEvent.change(company, { target: { value: "Metta Tech" } });
    fireEvent.blur(company);
    await waitFor(
      () => expect(within(block).getByLabelText("Company")).toHaveValue("Metta Tech"),
      WAIT,
    );
    expect(commands().map((e) => e.body)).toEqual(
      ["add-note", "edit-note", "delete-note", "set-number", "set-company"].map(
        (name) => recorded(name, DRAWINGS_STEPS).body,
      ),
    );
    expect(within(block).getByLabelText("Drawing no.")).toHaveValue("S-101");
  });

  it("arrow keys nudge the picked label; a refused move shows the engine's position again", async () => {
    const beam = drawingOf(BEAM);
    const moves: unknown[] = [];
    let answer = true;
    const view = render(
      <DrawingSheet
        drawing={beam}
        label="label:span1:bottom:1"
        onPick={() => undefined}
        onMove={(body) => {
          moves.push(body);
          return Promise.resolve(answer);
        }}
      />,
      { wrapper: AppProviders },
    );
    const box = view.getByRole("img");
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "ArrowRight", shiftKey: true });
    fireEvent.keyDown(box, { key: "a" });
    expect(moves).toEqual([
      {
        type: "move_drawing_label",
        drawing_id: beam.id,
        item_id: "label:span1:bottom:1",
        dx_mm: 0,
        dy_mm: -0.5,
      },
      {
        type: "move_drawing_label",
        drawing_id: beam.id,
        item_id: "label:span1:bottom:1",
        dx_mm: 5,
        dy_mm: 0,
      },
    ]);
    // shown where it went until the engine's drawing arrives; a refusal puts it back
    const at = () => json(nodeOf("label:span1:bottom:1", view.container), "x");
    expect(at()).toBeCloseTo(28.93);
    answer = false;
    fireEvent.keyDown(box, { key: "ArrowLeft" });
    await waitFor(() => expect(at()).toBeCloseTo(23.93));
  });

  it("a picked label changes its bars through the overrides; slab labels say why not (6.4b-3)", async () => {
    await openAt("set-company-beam");
    await waitFor(() => expect(itemNode("label:span1:bottom:1")).toBeDefined(), WAIT);
    fireEvent.click(nodeOf("label:span1:bottom:1"));
    const change = await within(dock()).findByRole("group", { name: "Change bars" }, WAIT);
    const field = within(change).getByLabelText("Bottom bars, span 1");
    expect(field).toHaveValue("");
    expect(change).toHaveTextContent("Now the design's choice");
    const scope = within(change).getByLabelText("Apply to");
    expect(scope).toHaveValue(""); // every member by default
    expect(
      within(scope)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual([
      "Every member (2)",
      "This member only: B1 (splits the drawing)",
      "This member only: B3 (splits the drawing)",
    ]);
    fireEvent.change(field, { target: { value: "3Y16" } });
    fireEvent.blur(field);
    await waitFor(() => expect(commands().length).toBe(1), WAIT);
    expect(commands()[0]?.body).toEqual(recorded("set-bars", DRAWINGS_STEPS).body);
    await waitFor(
      () => expect(within(dock()).getByLabelText("Bottom bars, span 1")).toHaveValue("3Y16"),
      WAIT,
    );
    await waitFor(() => expect(page()).toHaveTextContent("OUT OF DATE"), WAIT);
    // this member only
    fireEvent.change(within(dock()).getByLabelText("Apply to"), { target: { value: "B3" } });
    const again = within(dock()).getByLabelText("Bottom bars, span 1");
    fireEvent.change(again, { target: { value: "3Y20" } });
    fireEvent.blur(again);
    await waitFor(() => expect(commands().length).toBe(2), WAIT);
    expect(commands()[1]?.body).toEqual(recorded("set-bars-b3", DRAWINGS_STEPS).body);
    // a slab label: read-only, with the engine's reason
    const slab = drawingOf("drawing-slab").title;
    fireEvent.click(within(nav()).getByRole("button", { name: new RegExp(`^${slab}`) }));
    await waitFor(() => expect(itemNode("label:S1:x_span:bottom:1")).toBeDefined(), WAIT);
    fireEvent.click(nodeOf("label:S1:x_span:bottom:1"));
    expect(
      await within(dock()).findByText(/slab bars are read-only/, {}, WAIT),
    ).toBeInTheDocument();
    expect(within(dock()).queryByRole("group", { name: "Change bars" })).toBeNull();
  });

  it("a view's scale is chosen from its allowed scales; the sheet shows the engine's re-laid view (6.5a)", async () => {
    await openAt("set-bars-b3-target");
    const scales = await within(dock()).findByRole("region", { name: "View scales" }, WAIT);
    const elevation = within(scales).getByLabelText("Elevation");
    expect(elevation).toHaveValue("50");
    expect(
      within(elevation)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["1:20", "1:25", "1:50 (default)", "1:100"]);
    fireEvent.change(elevation, { target: { value: "100" } });
    await waitFor(() => expect(commands().length).toBe(1), WAIT);
    expect(commands()[0]?.body).toEqual(recorded("scale-elevation", DRAWINGS_STEPS).body);
    await waitFor(() => expect(sheet()).toHaveTextContent("Elevation 1:100"), WAIT);
    expect(within(dock()).getByLabelText("Elevation")).toHaveValue("100");
  });
});

describe("the Drawings page layout", () => {
  it("the sheet takes the whole centre: nothing is stacked under it", async () => {
    await openAt("view-after-design");
    await waitFor(() => expect(sheet()).toBeInTheDocument(), WAIT);
    const area = screen.getByTestId("sheet-area");
    expect(area).toHaveClass("flex-1", "min-h-0");
    expect(area.nextElementSibling).toBeNull(); // the last thing in the centre column
    // the drawing's panels live in the dock, not on the page
    for (const name of ["View scales", "Notes", "Title block", "Bar key"])
      expect(within(page()).queryByRole("region", { name })).toBeNull();
    expect(within(dock()).getByRole("region", { name: "Notes" })).toBeInTheDocument();
  });

  it("the Drawing tab opens with the page beside Properties and Calculations, and goes with it", async () => {
    await openAt("view-after-design");
    const tabs = screen.getByRole("tablist", { name: "Right panel" });
    await waitFor(() =>
      expect(within(tabs).getByRole("tab", { name: "Drawing" })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(["Properties", "Calculations", "Drawing"]);
    // a list row selects its members: the Drawing tab stays
    const [row] = within(nav()).getAllByRole("listitem");
    if (!row) throw new Error("no drawing listed");
    fireEvent.click(within(row).getByRole("button"));
    expect(useLayoutStore.getState().dockTab).toBe("drawing");
    fireEvent.mouseDown(within(tabs).getByRole("tab", { name: "Calculations" }));
    expect(useLayoutStore.getState().dockTab).toBe("calc");
    fireEvent.mouseDown(within(tabs).getByRole("tab", { name: "Drawing" }));
    openTab("Elements");
    expect(within(tabs).queryByRole("tab", { name: "Drawing" })).toBeNull();
    expect(useLayoutStore.getState().dockTab).toBe("calc"); // the tab chosen before
  });

  it("the new note field takes the panel's width", async () => {
    await openAt("view-after-design");
    const notes = await within(dock()).findByRole("region", { name: "Notes" }, WAIT);
    const field = within(notes).getByLabelText("New note").closest("div.flex-col");
    expect(field).toHaveClass("flex-1");
  });

  it("the drawing list folds to a strip and back", async () => {
    await openAt("view-after-design");
    await waitFor(() => expect(nav()).toBeInTheDocument(), WAIT);
    fireEvent.click(within(nav()).getByRole("button", { name: "Collapse drawing list" }));
    expect(within(page()).queryByRole("navigation", { name: "Drawings" })).toBeNull();
    const expand = within(page()).getByRole("button", { name: "Expand drawing list" });
    expect(expand).toHaveAttribute("aria-expanded", "false");
    expect(sheet()).toBeInTheDocument();
    fireEvent.click(expand);
    expect(nav()).toBeInTheDocument();
  });

  it("F shows the sheet alone over the window; F or Esc restores; not while typing", async () => {
    await openAt("view-after-design");
    await waitFor(() => expect(sheet()).toBeInTheDocument(), WAIT);
    const area = () => screen.getByTestId("sheet-area");
    fireEvent.keyDown(window, { key: "f" });
    expect(area()).toHaveClass("fixed", "inset-0");
    expect(screen.getByRole("button", { name: "Exit full screen (F or Esc)" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(area()).not.toHaveClass("fixed");
    fireEvent.keyDown(window, { key: "F" });
    expect(area()).toHaveClass("fixed");
    fireEvent.keyDown(window, { key: "f" });
    expect(area()).not.toHaveClass("fixed");
    const note = within(dock()).getByLabelText("New note");
    fireEvent.keyDown(note, { key: "f" });
    expect(area()).not.toHaveClass("fixed");
    fireEvent.keyDown(window, { key: "f", ctrlKey: true });
    expect(area()).not.toHaveClass("fixed");
    fireEvent.click(screen.getByRole("button", { name: "Full screen (F)" }));
    expect(area()).toHaveClass("fixed");
    openTab("Elements"); // leaving the page ends it
    openTab("Drawings");
    await waitFor(() => expect(area()).not.toHaveClass("fixed"), WAIT);
  });

  it("a resize fits the sheet to the window again, after a zoom", async () => {
    const observers: (() => void)[] = [];
    const original = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      constructor(callback: () => void) {
        observers.push(callback);
      }
      observe() {}
      disconnect() {}
      unobserve() {}
    } as unknown as typeof ResizeObserver;
    try {
      await openAt("view-after-design");
      const beam = drawingOf("drawing-beam");
      await waitFor(() => expect(sheet()).toHaveAccessibleName(`Drawing ${beam.title}`), WAIT);
      const paper = () => {
        const node = nodes('[data-name="sheet-paper"]')[0];
        if (!node) throw new Error("no sheet");
        return node;
      };
      fireEvent.wheel(sheet(), { deltaY: -100, clientX: 100, clientY: 100 });
      const fit = (size: { width: number; height: number }) =>
        groupTransform(fitTo(layoutSheet(beam).paper, size, 16)).scaleX;
      expect(json(paper(), "scalex")).not.toEqual(fit(SIZE));
      SIZE.width = 1300;
      SIZE.height = 700;
      act(() => observers.forEach((o) => o()));
      expect(json(paper(), "scalex")).toEqual(fit({ width: 1300, height: 700 }));
    } finally {
      SIZE.width = 1000;
      SIZE.height = 600;
      globalThis.ResizeObserver = original;
    }
  });
});
