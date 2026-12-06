// The Loads tab (spec 14 step 2a) against the recorded engine session
// (`loads-session.json`): every request the UI sends equals a recorded one, every value shown
// is the engine's text. Two bays of beams B1-B7 on Ground, slabs S1 (left) and S2 (right),
// columns C1 on A/1 and C2 on B/1.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  LOADS_STEPS,
  RECORDED_PATH,
  installLoadsReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useLoadsStore } from "./loadsStore";
import { useCanvasStore } from "../canvas/canvasStore";
import { LAYOUT_STORAGE_KEY } from "../shell/layoutStore";

let engine: ReturnType<typeof installLoadsReplay>;

const SIZE = { width: 1000, height: 600 };
const descriptors = {
  clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
};
beforeAll(() => {
  for (const key of ["clientWidth", "clientHeight"] as const)
    Object.defineProperty(HTMLElement.prototype, key, {
      configurable: true,
      get: () => (key === "clientWidth" ? SIZE.width : SIZE.height),
    });
});
afterAll(() => {
  for (const [key, descriptor] of Object.entries(descriptors))
    if (descriptor) Object.defineProperty(HTMLElement.prototype, key, descriptor);
});

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useLoadsStore.getState().clear();
  useAppSettingsStore.setState({ open: false });
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

/** Open the recorded project as after step `from`, on the Loads tab, loads read. */
async function openLoads(from: string) {
  engine = installLoadsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, LOADS_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  openTab("Loads");
  await waitFor(() => expect(useLoadsStore.getState().combinations).not.toBeNull());
}

const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, LOADS_STEPS);
    return [step.method, step.route, step.body];
  });
async function sends(...names: string[]) {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}
const ribbon = () => screen.getByRole("toolbar", { name: "Loads tools" });
const command = (label: string) =>
  within(ribbon()).getByRole("button", { name: new RegExp(`^${label}`) });
const reasonOf = (element: HTMLElement) =>
  document.getElementById(element.getAttribute("aria-describedby") ?? "")?.textContent;
const select = (...ids: string[]) =>
  act(() => useSelectionStore.getState().select(ids.map((id) => `element:${id}`)));
const dialog = (name: string) => screen.getByRole("dialog", { name });
const number = (scope: HTMLElement, label: string, value: string) =>
  fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
const loadIds = () => useLoadsStore.getState().loads?.loads.map((l) => l.id);
const messages = () => useErrorStore.getState().errors.map((e) => e.message);

describe("load types", () => {
  it("ticks a type, and the engine's refusal to untick a used type goes to Messages", async () => {
    await openLoads("load");
    fireEvent.click(command("Load types…"));
    const types = dialog("Load types");
    expect(within(types).getByLabelText("Dead")).toBeDisabled();
    expect(within(types).getByLabelText("Dead")).toBeChecked();
    expect(types).toHaveTextContent("calculated in spec 16, not entered");
    expect(types).toHaveTextContent("Concrete unit weight 24 kN/m³ (BS 8110 Amd 3 default)");
    fireEvent.click(within(types).getByLabelText("Superimposed dead"));
    await sends("types-sdl");
    await waitFor(() =>
      expect(within(dialog("Load types")).getByLabelText("Superimposed dead")).toBeChecked(),
    );
  });

  it("unticking Imposed while loads use it is refused with the engine's count", async () => {
    await openLoads("area-office");
    fireEvent.click(command("Load types…"));
    fireEvent.click(within(dialog("Load types")).getByLabelText("Imposed"));
    await sends("types-untick-imposed");
    await waitFor(() =>
      expect(messages()).toContain("Imposed is used by 2 loads; delete them first"),
    );
    expect(within(dialog("Load types")).getByLabelText("Imposed")).toBeChecked();
  });

  it("Change in Settings opens the Settings window", async () => {
    await openLoads("load");
    fireEvent.click(command("Load types…"));
    fireEvent.click(
      within(dialog("Load types")).getByRole("button", { name: "Change in Settings" }),
    );
    expect(useAppSettingsStore.getState().open).toBe(true);
  });
});

describe("assigning loads", () => {
  it("load commands need a suitable selection and say why", async () => {
    await openLoads("types-sdl");
    expect(command("Area load…")).toBeDisabled();
    expect(reasonOf(command("Area load…"))).toBe("Select slabs on the plan");
    expect(reasonOf(command("Line load…"))).toBe("Select beams or cantilever slabs on the plan");
    expect(reasonOf(command("Point load…"))).toBe("Select one beam or column on the plan");
    select("S1", "B1");
    expect(command("Area load…")).toBeEnabled();
    expect(command("Line load…")).toBeEnabled();
    expect(command("Point load…")).toBeDisabled(); // two elements
  });

  it("an area load on two slabs: the request as typed, the value from the engine", async () => {
    await openLoads("types-sdl");
    select("S1", "S2");
    fireEvent.click(command("Area load…"));
    const form = dialog("Area load");
    expect(form).toHaveTextContent("On S1, S2.");
    expect(within(form).getByLabelText("Load type")).toHaveValue("imposed");
    number(form, "Value", "2.5");
    fireEvent.change(within(form).getByLabelText("Description"), { target: { value: "Office" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("area-office");
    await waitFor(() => expect(loadIds()).toEqual(["L1", "L2"]));
    expect(screen.queryByRole("dialog", { name: "Area load" })).toBeNull();
  });

  it("the wall helper in both modes; the engine computes the line load", async () => {
    await openLoads("area-office");
    select("B1");
    fireEvent.click(command("Line load…"));
    let form = dialog("Line load");
    expect(within(form).getByLabelText("Load type")).toHaveValue("superimposed_dead");
    fireEvent.change(within(form).getByLabelText("Load from"), {
      target: { value: "unit_weight" },
    });
    number(form, "Wall height", "3000");
    number(form, "Thickness", "225");
    number(form, "Unit weight", "20");
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("line-wall-a");
    await waitFor(() => expect(useLoadsStore.getState().loads?.loads[2]?.value_text).toBe("13.5"));
    select("B4");
    fireEvent.click(command("Line load…"));
    form = dialog("Line load");
    // the last wall is offered again (remembered, not a default)
    fireEvent.change(within(form).getByLabelText("Load from"), {
      target: { value: "area_weight" },
    });
    expect(within(form).getByLabelText("Wall height")).toHaveValue("3000");
    number(form, "Weight per m²", "3.6");
    number(form, "Openings", "20");
    fireEvent.change(within(form).getByLabelText("Description"), {
      target: { value: "Blockwork" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("line-wall-a", "line-wall-b");
    await waitFor(() =>
      expect(useLoadsStore.getState().loads?.loads[3]?.description).toBe(
        "Blockwork: Wall 3000 mm × 3.6 kN/m², less 20 % openings",
      ),
    );
  });

  it("point loads: on a beam at a position (past the end refused), on a column at a storey", async () => {
    await openLoads("line-value");
    select("B1");
    fireEvent.click(command("Point load…"));
    let form = dialog("Point load");
    number(form, "Value", "25");
    number(form, "Position from the beam start", "7000");
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("point-beam-past-end");
    await waitFor(() => expect(messages().join()).toContain("past the end of B1"));
    number(dialog("Point load"), "Position from the beam start", "2000");
    fireEvent.click(within(dialog("Point load")).getByRole("button", { name: "Add" }));
    await sends("point-beam-past-end", "point-beam");
    select("C2");
    fireEvent.click(command("Point load…"));
    form = dialog("Point load");
    fireEvent.change(within(form).getByLabelText("Load type"), { target: { value: "dead" } });
    expect(within(form).getByLabelText("At storey")).toHaveValue("S1");
    number(form, "Value", "40");
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("point-beam-past-end", "point-beam", "point-column");
  });
});

describe("point load dialog follows the selection", () => {
  it("a column picked while the dialog is open gets its storey (never an empty storey)", async () => {
    await openLoads("point-beam");
    select("B1");
    fireEvent.click(command("Point load…"));
    expect(
      within(dialog("Point load")).getByLabelText("Position from the beam start"),
    ).toBeInTheDocument();
    select("C2"); // the selection moves on while the dialog is open
    const form = dialog("Point load");
    expect(within(form).getByLabelText("At storey")).toHaveValue("S1");
    fireEvent.change(within(form).getByLabelText("Load type"), { target: { value: "dead" } });
    number(form, "Value", "40");
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await sends("point-column");
  });
});

describe("loads in the Properties panel", () => {
  it("lists the engine's loads on the element; edits on blur; delete; undo", async () => {
    await openLoads("point-column");
    select("S1");
    const loads = await screen.findByRole("region", { name: "Loads" });
    const row = within(loads).getByRole("listitem", { name: "Load L1" });
    expect(row).toHaveTextContent("L1 · Imposed · 2.50 kN/m²");
    const value = within(row).getByLabelText("Value of L1");
    fireEvent.change(value, { target: { value: "3" } });
    fireEvent.blur(value);
    await sends("edit-value");
    await waitFor(() =>
      expect(
        within(screen.getByRole("region", { name: "Loads" })).getByRole("listitem", {
          name: "Load L1",
        }),
      ).toHaveTextContent("3.00 kN/m²"),
    );
    const description = within(screen.getByRole("listitem", { name: "Load L1" })).getByLabelText(
      "Description of L1",
    );
    fireEvent.change(description, { target: { value: "Storage" } });
    fireEvent.keyDown(description, { key: "Enter" });
    await sends("edit-value", "edit-description");
    select("B1");
    const beamLoads = await screen.findByRole("region", { name: "Loads" });
    expect(within(beamLoads).getByRole("listitem", { name: "Load L6" })).toHaveTextContent(
      "25.0 kN at 2000",
    );
    fireEvent.click(within(beamLoads).getByRole("button", { name: "Delete load L6" }));
    await sends("edit-value", "edit-description", "delete-load");
    await waitFor(() => expect(loadIds()).not.toContain("L6"));
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("edit-value", "edit-description", "delete-load", "undo-delete");
    await waitFor(() => expect(loadIds()).toContain("L6"));
  });

  it("shows nothing outside the Loads tab", async () => {
    await openLoads("point-column");
    openTab("Elements");
    select("S1");
    await screen.findByRole("region", { name: "Properties" });
    expect(screen.queryByRole("region", { name: "Loads" })).toBeNull();
  });
});

describe("concrete unit weight in Settings", () => {
  it("a value, then empty for the code default; the Load types dialog shows the engine's", async () => {
    await openLoads("undo-delete");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const field = await screen.findByLabelText("Concrete unit weight (empty: design code default)");
    fireEvent.change(field, { target: { value: "23.5" } });
    fireEvent.blur(field);
    await sends("settings-unit-weight");
    await waitFor(() =>
      expect(useLoadsStore.getState().combinations?.concrete_unit_weight_kN_per_m3).toBe(23.5),
    );
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.blur(field);
    await sends("settings-unit-weight", "settings-code-default");
    act(() => useAppSettingsStore.getState().setOpen(false));
    await waitFor(() =>
      expect(useLoadsStore.getState().combinations?.concrete_unit_weight_is_default).toBe(true),
    );
    fireEvent.click(command("Load types…"));
    expect(dialog("Load types")).toHaveTextContent(
      "Concrete unit weight 24 kN/m³ (BS 8110 Amd 3 default)",
    );
  });
});

describe("loads library", () => {
  it("adds a preset, applies it, edits it, reapplies after the engine's preview, deletes it", async () => {
    await openLoads("undo-delete"); // same settings as after the unit weight steps
    select("S1", "S2");
    fireEvent.click(command("Library…"));
    let library = dialog("Loads library");
    expect(library).toHaveTextContent("No presets yet.");
    fireEvent.click(within(library).getByRole("button", { name: "New preset" }));
    const form = within(library).getByRole("group", { name: "New preset" });
    fireEvent.change(within(form).getByLabelText("Preset name"), {
      target: { value: "Office floor" },
    });
    number(form, "Superimposed dead", "1.5");
    number(form, "Imposed", "2.5");
    fireEvent.click(within(form).getByRole("button", { name: "Add preset" }));
    await sends("preset-add");
    library = dialog("Loads library");
    const preset = await within(library).findByRole("listitem", { name: "Preset Office floor" });
    expect(preset).toHaveTextContent("Superimposed dead 1.50 · Imposed 2.50 kN/m²");
    expect(preset).toHaveTextContent("Not applied");
    fireEvent.click(within(preset).getByRole("button", { name: "Apply to S1, S2" }));
    await sends("preset-add", "preset-apply");
    await waitFor(() =>
      expect(
        within(dialog("Loads library")).getByRole("listitem", { name: "Preset Office floor" }),
      ).toHaveTextContent("Applied to S1, S2"),
    );
    const item = () =>
      within(dialog("Loads library")).getByRole("listitem", { name: "Preset Office floor" });
    fireEvent.click(within(item()).getByRole("button", { name: "Edit" }));
    const edit = within(dialog("Loads library")).getByRole("group", { name: "Edit Office floor" });
    expect(within(edit).getByLabelText("Imposed")).toHaveValue("2.5");
    number(edit, "Imposed", "3");
    fireEvent.click(within(edit).getByRole("button", { name: "Save preset" }));
    await sends("preset-add", "preset-apply", "preset-edit");
    // the copied loads keep 2.50 until reapplied
    const imposedOnS1 = () =>
      useLoadsStore
        .getState()
        .loads?.loads.filter((l) => l.preset_id === "LP1" && l.load_type === "imposed")
        .map((l) => l.value_text);
    await waitFor(() => expect(imposedOnS1()).toEqual(["2.50", "2.50"]));
    fireEvent.click(within(item()).getByRole("button", { name: "Reapply…" }));
    await sends("preset-add", "preset-apply", "preset-edit", "preset-reapply-preview");
    const alert = await within(item()).findByRole("alert");
    expect(alert).toHaveTextContent("Replaces 4 loads on S1, S2 with 4 from Office floor.");
    fireEvent.click(within(alert).getByRole("button", { name: "Reapply" }));
    await sends(
      "preset-add",
      "preset-apply",
      "preset-edit",
      "preset-reapply-preview",
      "preset-reapply",
    );
    await waitFor(() => expect(imposedOnS1()).toEqual(["3.00", "3.00"]));
    fireEvent.click(within(item()).getByRole("button", { name: "Delete" }));
    await sends(
      "preset-add",
      "preset-apply",
      "preset-edit",
      "preset-reapply-preview",
      "preset-reapply",
      "preset-delete",
    );
    await waitFor(() => expect(dialog("Loads library")).toHaveTextContent("No presets yet."));
  });

  it("Apply needs slabs selected", async () => {
    await openLoads("preset-add");
    select("B1");
    fireEvent.click(command("Library…"));
    const preset = within(dialog("Loads library")).getByRole("listitem", {
      name: "Preset Office floor",
    });
    expect(within(preset).getByRole("button", { name: "Apply to selected slabs" })).toBeDisabled();
  });
});

describe("combinations", () => {
  it("prints the engine's combinations, factor working and clause for the ticked types", async () => {
    await openLoads("types-sdl");
    fireEvent.click(command("Combinations"));
    const table = within(dialog("Load combinations")).getByRole("table");
    const engine = recorded("combinations-after-types-sdl", LOADS_STEPS).response as {
      combinations: {
        name: string;
        clause: string;
        factors: { load_type: string; text: string }[];
      }[];
    };
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Combination", "Dead", "Superimposed dead", "Imposed", "Clause"]);
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(engine.combinations.length);
    engine.combinations.forEach((c, i) => {
      const cells = within(rows[i] as HTMLElement)
        .getAllByRole("cell")
        .map((td) => td.textContent);
      expect(within(rows[i] as HTMLElement).getByRole("rowheader")).toHaveTextContent(c.name);
      const text = (type: string) => c.factors.find((f) => f.load_type === type)?.text ?? "–";
      expect(cells).toEqual([text("dead"), text("superimposed_dead"), text("imposed"), c.clause]);
    });
    expect(dialog("Load combinations")).toHaveTextContent("Self-weight uses 24 kN/m³.");
  });
});

describe("loads on the plan", () => {
  const nodes = (name: string) => [...document.querySelectorAll(`[data-name="${name}"]`)];
  const texts = (name: string) => nodes(name).map((n) => n.textContent);
  const ids = (name: string) => nodes(name).map((n) => n.getAttribute("data-id"));
  const show = (label: string) =>
    fireEvent.click(
      within(screen.getByRole("toolbar", { name: "Loads tools" })).getByRole("button", {
        name: new RegExp(`^${label}`),
      }),
    );

  it("draws the engine's texts for slabs, beams and point loads; the filter picks them", async () => {
    await openLoads("point-column");
    act(() => useCanvasStore.getState().setTransform({ scale: 0.05, tx: 100, ty: 500 }));
    expect(texts("slab-load-text")).toEqual(["Q 2.50 kN/m²", "Q 2.50 kN/m²"]);
    expect(ids("beam-load")).toEqual(["B1", "B2", "B4"]);
    expect(texts("beam-load-text")).toEqual(["G 13.5 kN/m", "Q 5.0 kN/m", "G 8.6 kN/m"]);
    expect(texts("point-load-text")).toEqual(["25.0 kN", "40.0 kN"]);
    expect(nodes("no-imposed-hatch")).toHaveLength(0); // both slabs carry an imposed load
    show("Imposed");
    expect(texts("slab-load-text")).toEqual(["Qk 2.50 kN/m²", "Qk 2.50 kN/m²"]);
    expect(texts("beam-load-text")).toEqual(["Qk 5.0 kN/m"]);
    expect(ids("point-load")).toEqual(["L6"]);
    show("Dead");
    expect(texts("slab-load-text")).toEqual([]);
    expect(ids("point-load")).toEqual(["L7"]);
    show("SDL");
    expect(texts("beam-load-text")).toEqual(["SDL 13.5 kN/m", "SDL 8.6 kN/m"]);
    expect(window.localStorage.getItem(LAYOUT_STORAGE_KEY)).toContain(
      '"loadFilter":"superimposed_dead"',
    );
  });

  it("slab load text sits below the wrapped slab label; point values clear every label", async () => {
    await openLoads("point-column");
    act(() => useCanvasStore.getState().setTransform({ scale: 0.05, tx: 100, ty: 500 }));
    const font = 11;
    const at = (n: Element, key: string) => Number(n.getAttribute(`data-${key}`));
    const slabLabel = nodes("element-label").find((n) => n.textContent?.startsWith("S1 "));
    const slabLoad = nodes("slab-load-text").find((n) => n.getAttribute("data-id") === "S1");
    if (!slabLabel || !slabLoad) throw new Error("S1 label and load text");
    expect(slabLabel.textContent).toBe("S1 150 two-way"); // wraps to two lines in its box
    // first line centred on the label's y; the second below it; the load text under both
    expect(at(slabLoad, "y")).toBeGreaterThanOrEqual(at(slabLabel, "y") - font / 2 + 2 * font);
    const boxOf = (n: Element, centred: boolean) => {
      const w = (n.textContent ?? "").length * font * 0.55;
      const x = at(n, "x");
      const y = at(n, "y");
      return centred
        ? { x0: x - w / 2, x1: x + w / 2, y0: y - font / 2, y1: y + font / 2 }
        : { x0: x - w / 2, x1: x + w / 2, y0: y, y1: y + font };
    };
    const hit = (a: ReturnType<typeof boxOf>, b: ReturnType<typeof boxOf>) =>
      a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
    const labels = [...nodes("element-label"), ...nodes("element-size"), ...nodes("issue-badge")];
    const values = nodes("point-load-text");
    expect(values.map((n) => n.textContent)).toEqual(["25.0 kN", "40.0 kN"]);
    for (const value of values)
      for (const l of labels) expect(hit(boxOf(value, false), boxOf(l, true))).toBe(false);
  });

  it("hatches slabs without an imposed load; no load text where none", async () => {
    await openLoads("types-sdl");
    act(() => useCanvasStore.getState().setTransform({ scale: 0.05, tx: 100, ty: 500 }));
    expect(nodes("no-imposed-hatch")).toHaveLength(2);
    expect(texts("slab-load-text")).toEqual([]);
  });

  it("hides slab text too wide for the slab on screen; nothing on the Elements tab", async () => {
    await openLoads("point-column");
    act(() => useCanvasStore.getState().setTransform({ scale: 0.005, tx: 100, ty: 500 }));
    // 6 m slab = 30 px wide; "Q 2.50 kN/m²" needs about 73 px
    expect(texts("slab-load-text")).toEqual([]);
    expect(texts("beam-load-text")).toHaveLength(3);
    openTab("Elements");
    expect(nodes("loads")).toHaveLength(0);
  });
});

describe("imposed load reduction in Settings", () => {
  it("the checkbox sends the setting both ways and shows the engine's value", async () => {
    await openLoads("undo-delete");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const box = await screen.findByRole("checkbox", {
      name: "Reduce imposed floor load by the number of floors carried (columns, walls, foundations)",
    });
    expect(box).toBeChecked();
    fireEvent.click(box);
    await sends("settings-reduction-off");
    await waitFor(() => expect(box).not.toBeChecked());
    expect(useProjectStore.getState().opened?.project.settings.imposed_load_reduction).toBe(false);
    fireEvent.click(box);
    await sends("settings-reduction-off", "settings-reduction-on");
    await waitFor(() => expect(box).toBeChecked());
  });
});
