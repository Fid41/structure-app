// Designing the building's slabs in the app (spec 19 step 3b-2), against the recorded engine
// session (slab-design-session.json): two 6000 × 4500 bays, S1 a corner panel (Case 8) that
// fails at 150 mm; its shared edge overridden discontinuous → out of date → Re-run → Case 9.
// Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  RECORDED_PATH,
  installSlabDesignReplay,
  recorded,
  SLAB_DESIGN_STEPS,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useSlabDesignStore } from "./beamDesignStore";
import { useResultsView } from "./BeamsPage";

const WAIT = { timeout: 4000 };
let engine: ReturnType<typeof installSlabDesignReplay>;
let savePdf: ReturnType<typeof vi.fn<FilesBridge["savePdf"]>>;
let saveCsv: ReturnType<typeof vi.fn<FilesBridge["saveCsv"]>>;
let pdfBodies: unknown[];

beforeEach(() => {
  useLayoutStore.setState({
    ...LAYOUT_DEFAULTS,
    calcPanelOpen: true,
    dockTab: "calc",
    calcChosen: true,
  });
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useAnalysisStore.getState().reset();
  useSelectionStore.getState().clear();
  useSlabDesignStore.getState().reset();
  useResultsView.setState({ view: "columns" });
  useAppSettingsStore.getState().setOpen(false);
  installFakeProjectEngine().addFile(RECORDED_PATH);
  savePdf = vi.fn<FilesBridge["savePdf"]>(() =>
    Promise.resolve({ saved: true, path: "D:/S1.pdf" }),
  );
  saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
    Promise.resolve({ saved: true, path: "D:/slabs.csv" }),
  );
  window.files = { savePdf, saveCsv };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
  uninstallFakeProjectEngine();
});

async function openAt(from: string) {
  engine = installSlabDesignReplay(from);
  pdfBodies = [];
  const replay = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(String(input)).pathname;
    if (path.endsWith("/calc-sheet")) {
      pdfBodies.push(JSON.parse(String(init?.body)));
      return Promise.resolve(new Response(new TextEncoder().encode("%PDF-1.4 slab")));
    }
    if (path.endsWith("/slabs.csv"))
      return Promise.resolve(new Response(new Uint8Array([0xef, 0xbb, 0xbf, 83])));
    return replay(input, init);
  });
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  await act(() => useGridsStoreysStore.getState().refresh());
  await act(() => useValidationStore.getState().validate());
}

const actions = () => screen.getByRole("toolbar", { name: "Model actions" });
const action = (name: string) => within(actions()).getByRole("button", { name });
const panel = () => screen.getByRole("complementary", { name: "Calc panel" });
const select = (id: string) => act(() => useSelectionStore.getState().select([`element:${id}`]));
const response = (name: string) =>
  recorded(name, SLAB_DESIGN_STEPS).response as {
    edges_text: string;
    sections: { label: string; bars: string }[];
  };

describe("a designed slab in the Calculations panel", () => {
  it("shows the method, panel case, sections and the stored steps; failures first", async () => {
    await openAt("view-after-design");
    select("S1");
    await waitFor(() => expect(panel()).toHaveTextContent("two-way panel"), WAIT);
    const s1 = response("design-s1");
    expect(panel()).toHaveTextContent(s1.edges_text);
    expect(s1.edges_text).toBe("Case 8 — three edges discontinuous (one short edge continuous)");
    const sections = within(panel()).getByRole("table", { name: "Slab sections" });
    for (const s of s1.sections) {
      expect(sections).toHaveTextContent(s.label);
      expect(sections).toHaveTextContent(s.bars);
    }
    expect(sections).toHaveTextContent("Short span (lx)");
    expect(sections).toHaveTextContent("✗ Fails");
    const failures = within(panel()).getByRole("region", { name: "Failures" });
    expect(
      within(failures).getByRole("button", { name: /^Increase thickness from 150 to 175/ }),
    ).toBeEnabled();
    // the slab's step groups are labelled as the PDF labels them
    expect(panel()).toHaveTextContent("Short span (lx)");
  });

  it("exports the stored slab's calc sheet", async () => {
    await openAt("view-after-design");
    select("S1");
    fireEvent.click(await within(panel()).findByRole("button", { name: "Export PDF" }, WAIT));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).not.toHaveTextContent("OUT OF DATE");
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalled(), WAIT);
    expect(savePdf.mock.calls[0]?.[0]).toBe("S1-calc-sheet.pdf");
    expect(pdfBodies[0]).toMatchObject({ detail: "standard" });
  });
});

describe("edge overrides in Properties", () => {
  it("Discontinuous sends the recorded edit; S1 out of date; Re-run gives the new case", async () => {
    await openAt("view-after-design");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("S1");
    const props = await screen.findByRole("region", { name: "Properties" });
    const edges = within(props).getByRole("group", { name: "Edges" });
    expect(edges).toHaveTextContent("Case 8 — three edges discontinuous");
    const selects = within(edges).getAllByRole("combobox");
    expect(selects).toHaveLength(4);
    expect(selects.every((s) => (s as HTMLSelectElement).value === "auto")).toBe(true);
    // the shared beam: detected continuous with its reason
    const sharedIndex = [...edges.querySelectorAll("p")].findIndex((p) =>
      p.textContent?.startsWith("Detected: continuous (slab S2 across)"),
    );
    expect(sharedIndex).toBeGreaterThanOrEqual(0);
    const shared = selects[sharedIndex - 1] as HTMLElement; // first <p> is the case text
    fireEvent.change(shared, { target: { value: "discontinuous" } });
    await waitFor(() => {
      const sent = engine.edits().filter((c) => c.path === "/api/v1/commands");
      expect(sent.at(-1)?.body).toEqual(recorded("edge-s1", SLAB_DESIGN_STEPS).body);
    }, WAIT);
    act(() => useLayoutStore.setState({ dockTab: "calc", calcChosen: true }));
    await waitFor(() => expect(panel()).toHaveTextContent("Out of date: inputs changed"), WAIT);
    fireEvent.click(action("Validate"));
    await waitFor(() => expect(action("Re-run out-of-date")).toBeEnabled(), WAIT);
    fireEvent.click(action("Re-run out-of-date"));
    await waitFor(
      () => expect(panel()).toHaveTextContent("Case 9 — four edges discontinuous"),
      WAIT,
    );
    expect(panel()).not.toHaveTextContent("Out of date: inputs changed");
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});

describe("the Slabs table", () => {
  it("lists the designed slabs with the engine's texts, selects and exports CSV", async () => {
    await openAt("view-after-design");
    openTab("Results");
    fireEvent.click(screen.getByRole("button", { name: "Slabs" }));
    const table = await screen.findByRole("region", { name: "Slabs" }, WAIT);
    const rows = await within(table).findAllByRole("row", {}, WAIT);
    const s1 = rows.find((r) => r.textContent?.startsWith("S1")) as HTMLElement;
    expect(s1).toHaveTextContent("Case 8 — three edges discontinuous");
    expect(s1).toHaveTextContent("4.50 × 6.00");
    expect(s1).toHaveTextContent("✗ Fail");
    fireEvent.click(s1);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:S1"]);
    fireEvent.click(within(table).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv.mock.calls[0]?.[0]).toBe("Untitled project-slabs.csv");
  });
});

describe("Settings → Slab detailing", () => {
  it("the largest slab bar goes through the project settings", async () => {
    await openAt("design-s1-rerun");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const settings = await screen.findByRole("dialog", { name: "Settings" });
    fireEvent.change(within(settings).getByLabelText("Largest slab bar"), {
      target: { value: "20" },
    });
    await waitFor(() => {
      const sent = engine.edits().filter((c) => c.path === "/api/v1/project/settings");
      expect(sent.at(-1)?.body).toEqual(recorded("settings-slab-bars", SLAB_DESIGN_STEPS).body);
    }, WAIT);
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});

describe("the slab sections table", () => {
  it("keeps each value on one line with its unit", async () => {
    await openAt("view-after-design");
    select("S1");
    const sections = await within(panel()).findByRole("table", { name: "Slab sections" }, WAIT);
    const values = within(sections)
      .getAllByRole("cell")
      .filter((c) => /kN·m\/m|mm²\/m|@/.test(c.textContent ?? ""));
    expect(values.length).toBeGreaterThan(0);
    for (const c of values) expect(c).toHaveClass("whitespace-nowrap");
    expect(sections.parentElement).toHaveClass("overflow-x-auto");
  });
});
