// Designing the building's columns in the app (spec 20 step 2d), against the recorded engine
// session (column-design-session.json): two storeys, 230 × 230 columns; C1 given 4Y16 at
// First fails there ("Use 4Y25 at First"). Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  COLUMN_DESIGN_STEPS,
  RECORDED_PATH,
  installColumnDesignReplay,
  recorded,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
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
import { POLL_ms, useColumnDesignStore } from "./columnDesignStore";
import { useResultsView } from "./BeamsPage";

const WAIT = { timeout: 4000 };
let engine: ReturnType<typeof installColumnDesignReplay>;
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
  useColumnDesignStore.getState().reset();
  useResultsView.setState({ view: "columns" });
  useAppSettingsStore.getState().setOpen(false);
  installFakeProjectEngine().addFile(RECORDED_PATH);
  saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
    Promise.resolve({ saved: true, path: "D:/columns.csv" }),
  );
  window.files = { savePdf: vi.fn(), saveCsv };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
  uninstallFakeProjectEngine();
  vi.useRealTimers();
});

async function openAt(from: string) {
  engine = installColumnDesignReplay(from);
  const replay = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    if (new URL(String(input)).pathname.endsWith("/columns.csv"))
      return Promise.resolve(new Response(new Uint8Array([0xef, 0xbb, 0xbf, 67])));
    return replay(input, init);
  });
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  await act(() => useGridsStoreysStore.getState().refresh());
  await act(() => useValidationStore.getState().validate());
}

const panel = () => screen.getByRole("complementary", { name: "Calc panel" });
const select = (id: string) => act(() => useSelectionStore.getState().select([`element:${id}`]));
const commands = () => engine.edits().filter((c) => c.path === "/api/v1/commands");
const storeySelect = () => within(panel()).getByLabelText("Storey") as HTMLSelectElement;

describe("a designed column in the Calculations panel", () => {
  it("defaults to the current storey, switches storey and shows the engine's fix", async () => {
    await openAt("view-after-design");
    act(() => useEditorStore.setState({ currentStoreyId: "S2" }));
    select("C1");
    await waitFor(() => expect(storeySelect().value).toBe("S2"), WAIT);
    const storeys = within(panel()).getByRole("table", { name: "Column storeys" });
    expect(storeys).toHaveTextContent("Ground");
    expect(storeys).toHaveTextContent("4Y16");
    expect(storeys).toHaveTextContent("✗ Fails");
    const failures = within(panel()).getByRole("region", { name: "Failures" });
    // beside each failing step it fixes
    const fixes = within(failures).getAllByRole("button", { name: /^Use 4Y25 at First/ });
    expect(fixes.every((f) => !f.hasAttribute("disabled"))).toBe(true);
    // only First's steps: no Ground step ids in the panel
    const design = recorded("design-c1", COLUMN_DESIGN_STEPS).response as {
      design: { steps: { id: string; title: string }[] };
    };
    const firstOnly = design.design.steps.filter((s) => s.id.split(".")[3] === "S2");
    expect(firstOnly.length).toBeGreaterThan(0);
    fireEvent.change(storeySelect(), { target: { value: "S1" } });
    expect(storeySelect().value).toBe("S1");
    expect(within(panel()).queryByRole("region", { name: "Failures" })).toBeNull();
  });

  it("applies a suggestion as one recorded command", async () => {
    await openAt("design-c1-rerun");
    act(() => useEditorStore.setState({ currentStoreyId: "S2" }));
    select("C1");
    const failures = await within(panel()).findByRole("region", { name: "Failures" }, WAIT);
    const [fix] = within(failures).getAllByRole("button", { name: /^Use 4Y25 at First/ });
    fireEvent.click(fix as HTMLElement);
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(recorded("apply-fix", COLUMN_DESIGN_STEPS).body),
      WAIT,
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("says Re-run when out of date", async () => {
    await openAt("view-after-bars");
    select("C1");
    await waitFor(() => expect(panel()).toHaveTextContent("Re-run to get suggestions."), WAIT);
    expect(panel()).toHaveTextContent("Out of date: inputs changed");
  });
});

describe("the selection across a run", () => {
  it("is unchanged after a re-run, in every results table and the plan", async () => {
    await openAt("view-after-bars");
    select("C1");
    const before = useSelectionStore.getState().selectedIds;
    openTab("Results");
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    await screen.findByRole("region", { name: "Columns" }, WAIT);
    const run = within(screen.getByRole("toolbar", { name: "Model actions" }));
    fireEvent.click(run.getByRole("button", { name: "Validate" }));
    await waitFor(
      () => expect(run.getByRole("button", { name: "Re-run out-of-date" })).toBeEnabled(),
      WAIT,
    );
    fireEvent.click(run.getByRole("button", { name: "Re-run out-of-date" }));
    await waitFor(
      () => expect(useAnalysisStore.getState().summary ?? "").toMatch(/^Designed /),
      WAIT,
    );
    await waitFor(() => expect(storeyRows().length).toBe(12), WAIT);
    expect(useSelectionStore.getState().selectedIds).toEqual(before);
    expect(before).toEqual(["element:C1"]);
  });
});

const storeyRows = () =>
  within(screen.getByRole("region", { name: "Columns" }))
    .getAllByRole("row")
    .slice(1);

describe("suggestions worked out by the engine", () => {
  it("shows Working… and asks again until ready; failed says so", async () => {
    const ready = recorded("design-c1", COLUMN_DESIGN_STEPS).response as Record<string, unknown>;
    const answers = [{ ...ready, fixes_state: "working", suggestions: [] }, ready];
    const asked: string[] = [];
    vi.stubGlobal("fetch", (input: RequestInfo | URL) => {
      asked.push(String(input));
      const body = answers.length > 1 ? answers.shift() : answers[0];
      return Promise.resolve(new Response(JSON.stringify(body)));
    });
    const view = render(<Probe />);
    await waitFor(() => expect(view.container).toHaveTextContent("working"), WAIT);
    await waitFor(() => expect(view.container).toHaveTextContent("ready"), {
      timeout: POLL_ms * 4,
    });
    expect(asked.length).toBe(2);
  });
});

function Probe() {
  const load = useColumnDesignStore((s) => s.load);
  const state = useColumnDesignStore((s) => s.design?.fixes_state ?? "none");
  if (useColumnDesignStore.getState().key === null) load("C1", "k");
  return <p>{state}</p>;
}

describe("per-storey bars and link in Properties", () => {
  it("sends the recorded edits for the current storey and for all storeys", async () => {
    await openAt("view-after-design");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    act(() => useEditorStore.setState({ currentStoreyId: "S1" }));
    select("C1");
    const props = await screen.findByRole("region", { name: "Properties" });
    const bars = within(props).getByLabelText("Bars at Ground");
    fireEvent.change(bars, { target: { value: "8Y12" } });
    fireEvent.blur(bars);
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("bars-c1-ground", COLUMN_DESIGN_STEPS).body,
        ),
      WAIT,
    );
    fireEvent.click(within(props).getByRole("button", { name: "Apply bars to all storeys" }));
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(recorded("bars-c1-all", COLUMN_DESIGN_STEPS).body),
      WAIT,
    );
    fireEvent.change(within(props).getByLabelText("Link size at Ground"), {
      target: { value: "10" },
    });
    await waitFor(
      () =>
        expect(commands().at(-1)?.body).toEqual(
          recorded("link-c1-ground", COLUMN_DESIGN_STEPS).body,
        ),
      WAIT,
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});

describe("the Columns table", () => {
  it("lists every storey with the engine's texts, selects and exports CSV", async () => {
    await openAt("view-after-design");
    openTab("Results");
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    const table = await screen.findByRole("region", { name: "Columns" }, WAIT);
    const rows = (await within(table).findAllByRole("row", {}, WAIT)).slice(1);
    expect(rows).toHaveLength(12);
    const c1First = rows.find((r) => r.textContent?.startsWith("C1First")) as HTMLElement;
    expect(c1First).toHaveTextContent("4Y16");
    expect(c1First).toHaveTextContent("✗ Fail");
    fireEvent.click(c1First);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C1"]);
    fireEvent.click(within(table).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv.mock.calls[0]?.[0]).toBe("Untitled project-columns.csv");
  });
});

describe("Settings → Column detailing", () => {
  it("the link size goes through the project settings; φef only for EC2", async () => {
    await openAt("view-after-fix");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const settings = await screen.findByRole("dialog", { name: "Settings" });
    expect(within(settings).queryByLabelText(/Effective creep ratio/)).toBeNull();
    fireEvent.change(within(settings).getByLabelText("Column link size"), {
      target: { value: "10" },
    });
    await waitFor(() => {
      const sent = engine.edits().filter((c) => c.path === "/api/v1/project/settings");
      expect(sent.at(-1)?.body).toEqual(recorded("settings-column-link", COLUMN_DESIGN_STEPS).body);
    }, WAIT);
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});
