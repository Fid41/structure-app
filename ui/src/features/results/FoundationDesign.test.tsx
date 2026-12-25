// Designing the building's pads in the app (spec 22 step 1e), against the recorded engine
// session (foundation-design-session.json): four corner columns on pads, soil SP1; the pad gap
// setting raised so neighbouring pads are warned; F1 given 800 × 800 × 300 fails after the
// re-run. Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../api/generated/schema";
import { AppProviders } from "../../test/AppProviders";
import {
  FOUNDATION_DESIGN_STEPS,
  RECORDED_PATH,
  installFoundationDesignReplay,
  recorded,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useResultsView } from "./BeamsPage";
import { useFoundationDesignStore } from "./beamDesignStore";

type ModelResponse = components["schemas"]["ModelResponse"];
const WAIT = { timeout: 4000 };
// world (x, y) mm → screen (200 + 0.1 x, 500 − 0.1 y): the pads are 90 px wide.
const T = { scale: 0.1, tx: 200, ty: 500 };
const SIZE = { width: 1000, height: 600 };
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
let engine: ReturnType<typeof installFoundationDesignReplay>;
let saveCsv: ReturnType<typeof vi.fn<FilesBridge["saveCsv"]>>;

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
  useFoundationDesignStore.getState().reset();
  useResultsView.setState({ view: "foundations" });
  useAppSettingsStore.getState().setOpen(false);
  installFakeProjectEngine().addFile(RECORDED_PATH);
  saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
    Promise.resolve({ saved: true, path: "D:/foundations.csv" }),
  );
  window.files = { savePdf: vi.fn(), saveCsv };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
  uninstallFakeProjectEngine();
});

async function openAt(from: string) {
  engine = installFoundationDesignReplay(from);
  const replay = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    if (new URL(String(input)).pathname.endsWith("/foundations.csv"))
      return Promise.resolve(new Response(new Uint8Array([0xef, 0xbb, 0xbf, 70])));
    return replay(input, init);
  });
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  await act(() => useGridsStoreysStore.getState().refresh());
  const { path, project, code_label, history } = modelAfter(from);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  act(() => useEditorStore.getState().setCurrentStorey("S1"));
  act(() => useCanvasStore.getState().setTransform(T));
  return view;
}

/** The last model response at or before step `from` (job polls and results reads have none). */
function modelAfter(from: string): ModelResponse {
  const upTo = FOUNDATION_DESIGN_STEPS.findIndex((s) => s.name === from);
  const models = FOUNDATION_DESIGN_STEPS.slice(0, upTo + 1)
    .map((s) => s.response as Partial<ModelResponse>)
    .filter((r): r is ModelResponse => r.project !== undefined && r.history !== undefined);
  const last = models.at(-1);
  if (last === undefined) throw new Error(`no model response by ${from}`);
  return last;
}

const panel = () => screen.getByRole("complementary", { name: "Calc panel" });
const select = (id: string) => act(() => useSelectionStore.getState().select([`element:${id}`]));
const commands = () => engine.edits().filter((c) => c.path === "/api/v1/commands");
const footprint = (container: HTMLElement, id: string) =>
  container.querySelector(`[data-name="footprint"][data-id="${id}"]`);

describe("a designed pad", () => {
  it("is drawn at its designed size and its calc opens in the Calculations panel", async () => {
    const { container } = await openAt("view-after-design");
    const labels = () =>
      [...container.querySelectorAll('[data-name="element-label"]')].map((l) => l.textContent);
    expect(labels().join()).not.toContain("not sized");
    expect(footprint(container, "F1")).toHaveAttribute("data-strokewidth", "1");
    select("F1");
    // footings rank last among plan labels: selected, F1's shows in full
    expect(labels()).toContain("F1 ✓ pad (900 × 900 × 300)");
    await waitFor(() => expect(panel()).toHaveTextContent("Soil profile"), WAIT);
    expect(panel()).toHaveTextContent("900 × 900 × 300");
    expect(panel()).toHaveTextContent("Y12 @ 275");
    expect(within(panel()).getByRole("button", { name: "Export PDF" })).toBeEnabled();
  });

  it("an engineer's size smaller than needed is sent as recorded and fails after the re-run", async () => {
    await openAt("validate-gap");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("F1");
    const props = await screen.findByRole("region", { name: "Properties" });
    const sizes = [
      ["Length L", "800", "size-f1-l"],
      ["Width B", "800", "size-f1-b"],
      ["Thickness h", "300", "size-f1"],
    ] as const;
    for (const [label, value, step] of sizes) {
      const field = within(props).getByLabelText(label);
      fireEvent.change(field, { target: { value } });
      fireEvent.blur(field);
      await waitFor(
        () => expect(commands().at(-1)?.body).toEqual(recorded(step, FOUNDATION_DESIGN_STEPS).body),
        WAIT,
      );
    }
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("shows the failing design after the re-run", async () => {
    await openAt("design-f1-rerun");
    select("F1");
    await waitFor(() => expect(panel()).toHaveTextContent("800 × 800 × 300"), WAIT);
    expect(panel()).toHaveTextContent("✗");
  });

  it("lists Sizing first and applies a re-checked fix as recorded", async () => {
    await openAt("design-f1-rerun");
    select("F1");
    await waitFor(() => expect(panel()).toHaveTextContent("800 × 800 × 300"), WAIT);
    const groups = within(panel())
      .getAllByRole("button", { expanded: false })
      .map((b) => b.textContent?.replace(/\s*\(.*$/, ""))
      .filter((n) => ["Sizing", "Geometry", "Flexure", "Shear", "Detailing"].includes(n ?? ""));
    expect(groups[0]).toBe("Sizing");
    const [fix] = within(panel()).getAllByRole("button", {
      name: /Increase F1 plan from 800 × 800 to 900 × 900/,
    });
    if (fix === undefined) throw new Error("no fix button");
    fireEvent.click(fix);
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(recorded("fix-f1", FOUNDATION_DESIGN_STEPS).body),
      WAIT,
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("typed bars are sent as recorded", async () => {
    await openAt("foundations-rerun");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("F1");
    const props = await screen.findByRole("region", { name: "Properties" });
    const bars = within(props).getByLabelText("Bars along x");
    fireEvent.change(bars, { target: { value: "Y16 @ 200" } });
    fireEvent.blur(bars);
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(recorded("bars-f1", FOUNDATION_DESIGN_STEPS).body),
      WAIT,
    );
  });
});

describe("pads close together", () => {
  it("are warned in Problems and outlined on the plan", async () => {
    const { container } = await openAt("view-after-gap");
    await act(() => useValidationStore.getState().validate());
    act(() => useLayoutStore.getState().openDrawer("check"));
    const drawer = screen.getByRole("region", { name: "Problems" });
    expect(drawer).toHaveTextContent("F1 and F2 are 1600 mm apart: consider a combined footing");
    expect(drawer).toHaveTextContent("F3 and F4 are 1600 mm apart");
    expect(footprint(container, "F1")).toHaveAttribute("data-strokewidth", "2");
  });
});

describe("the Foundations table", () => {
  it("lists the pads with the engine's texts, selects and exports CSV", async () => {
    await openAt("view-after-design");
    openTab("Results");
    fireEvent.click(screen.getByRole("button", { name: "Foundations" }));
    const table = await screen.findByRole("region", { name: "Foundations" }, WAIT);
    const rows = (await within(table).findAllByRole("row", {}, WAIT)).slice(1);
    expect(rows).toHaveLength(4);
    const f1 = rows[0] as HTMLElement;
    expect(f1).toHaveTextContent("900 × 900 × 300");
    expect(f1).toHaveTextContent("✓ Pass");
    fireEvent.click(f1);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:F1"]);
    fireEvent.click(within(table).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv.mock.calls[0]?.[0]).toBe("Untitled project-foundations.csv");
  });
});

describe("Settings and Soils", () => {
  it("the pad gap goes through the project settings", async () => {
    await openAt("validate-after-design");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const settings = await screen.findByRole("dialog", { name: "Settings" });
    const gap = within(settings).getByLabelText("Warn when pads are closer than");
    fireEvent.change(gap, { target: { value: "2000" } });
    fireEvent.blur(gap);
    await waitFor(() => {
      const sent = engine.edits().filter((c) => c.path === "/api/v1/project/settings");
      expect(sent.at(-1)?.body).toEqual(recorded("settings-gap", FOUNDATION_DESIGN_STEPS).body);
    }, WAIT);
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("the Soils page switches a soil to net", async () => {
    await openAt("bars-f1");
    openTab("Soils");
    const basis = await screen.findByLabelText("Allowable basis of SP1");
    fireEvent.change(basis, { target: { value: "net" } });
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(recorded("soil-net", FOUNDATION_DESIGN_STEPS).body),
      WAIT,
    );
  });
});

describe("combined and strap footings (spec 22 step 2d)", () => {
  it("the model check's actions send the recorded commands", async () => {
    await openAt("boundary-c2");
    await act(() => useValidationStore.getState().validate());
    act(() => useLayoutStore.getState().openDrawer("check"));
    const drawer = screen.getByRole("region", { name: "Problems" });
    fireEvent.click(
      within(drawer).getByRole("button", { name: "Use a combined footing for F3 + F4" }),
    );
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("combine-f3-f4", FOUNDATION_DESIGN_STEPS).body,
        ),
      WAIT,
    );
    fireEvent.click(within(drawer).getByRole("button", { name: "Use a strap footing" }));
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("use-strap", FOUNDATION_DESIGN_STEPS).body,
        ),
      WAIT,
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("a column's site boundary is set in Properties", async () => {
    await openAt("view-after-soil");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("C2");
    const props = await screen.findByRole("region", { name: "Properties" });
    const side = within(props).getByLabelText("Site boundary");
    expect(side).toHaveValue("none");
    fireEvent.change(side, { target: { value: "+x" } });
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("boundary-c2", FOUNDATION_DESIGN_STEPS).body,
        ),
      WAIT,
    );
  });

  it("a strap's interior pad and beam have their own overrides", async () => {
    await openAt("validate-after-strap");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("F1");
    const props = await screen.findByRole("region", { name: "Properties" });
    for (const label of [
      "Boundary pad L1",
      "Boundary pad bars along x",
      "Strap beam b",
      "Interior pad bars along y",
    ])
      expect(within(props).getByLabelText(label)).toBeInTheDocument();
    const l2 = within(props).getByLabelText("Interior pad L2");
    fireEvent.change(l2, { target: { value: "2000" } });
    fireEvent.blur(l2);
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("interior-f1", FOUNDATION_DESIGN_STEPS).body,
        ),
      WAIT,
    );
  });
});
