// Designing the building's beams in the app (spec 18 step 2b-1), against the recorded engine
// session (design-session.json): B1 230 × 250 fails, its "Increase h" suggestion is applied,
// Re-run designs it again and it passes. Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installDesignReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useAnalysisStore } from "../analysis/analysisStore";
import { resetErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useBeamDesignStore } from "./beamDesignStore";

const WAIT = { timeout: 4000 };
const PDF = new TextEncoder().encode("%PDF-1.4 beam");
let engine: ReturnType<typeof installDesignReplay>;
let savePdf: ReturnType<typeof vi.fn<FilesBridge["savePdf"]>>;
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
  useBeamDesignStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
  savePdf = vi.fn<FilesBridge["savePdf"]>(() =>
    Promise.resolve({ saved: true, path: "D:/B1.pdf" }),
  );
  window.files = { savePdf, saveCsv: vi.fn() };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
  uninstallFakeProjectEngine();
});

async function openAt(from: string) {
  engine = installDesignReplay(from);
  pdfBodies = [];
  const replay = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    if (!new URL(String(input)).pathname.endsWith("/calc-sheet")) return replay(input, init);
    pdfBodies.push(JSON.parse(String(init?.body)));
    return Promise.resolve(new Response(PDF));
  });
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  await act(() => useGridsStoreysStore.getState().refresh());
  // the opened project as the engine has it, and a model check made at its revision
  await act(() => useValidationStore.getState().validate());
}

const actions = () => screen.getByRole("toolbar", { name: "Model actions" });
const action = (name: string) => within(actions()).getByRole("button", { name });
const statusBar = () => screen.getByRole("contentinfo");
const panel = () => screen.getByRole("complementary", { name: "Calc panel" });
const select = (id: string) => act(() => useSelectionStore.getState().select([`element:${id}`]));

describe("Design", () => {
  it("runs the design job and shows the summary and the fails", async () => {
    await openAt("load");
    fireEvent.click(action("Design"));
    await waitFor(
      () => expect(statusBar()).toHaveTextContent("Designed 5 elements · 3 warnings"),
      WAIT,
    );
    expect(statusBar()).toHaveTextContent("✗ Fails 2");
    const jobs = engine.calls.filter((c) => c.path.startsWith("/api/v1/jobs/"));
    expect(jobs.map((c) => `${c.method} ${c.path}`)).toEqual([
      "POST /api/v1/jobs/design",
      "GET /api/v1/jobs/J1",
    ]);
  });
});

describe("a designed beam in the Calculations panel", () => {
  it("shows failures first with suggestions; a click applies the edit, then Re-run passes", async () => {
    await openAt("view-after-design");
    select("B1");
    const failures = await within(panel()).findByRole("region", { name: "Failures" }, WAIT);
    const increase = within(failures).getAllByRole("button", {
      name: /^Increase h from 250 to 275/,
    });
    fireEvent.click(increase[0] as HTMLElement);
    await waitFor(() => expect(panel()).toHaveTextContent("Out of date: inputs changed"), WAIT);
    const sent = engine.edits().filter((c) => c.path === "/api/v1/commands");
    expect(sent.at(-1)?.body).toEqual({
      type: "set_property",
      ids: ["B1"],
      field: "h_mm",
      value: 275,
    });
    expect(await screen.findByText(/Applied: Increase h from 250 to 275/)).toBeInTheDocument();
    fireEvent.click(action("Validate"));
    await waitFor(() => expect(action("Re-run out-of-date")).toBeEnabled(), WAIT);
    fireEvent.click(action("Re-run out-of-date"));
    await waitFor(() => expect(panel()).toHaveTextContent("All checks pass"), WAIT);
    expect(panel()).not.toHaveTextContent("Out of date: inputs changed");
  });

  it("exports the stored design's calc sheet, warning when it is out of date", async () => {
    await openAt("apply-h");
    select("B1");
    fireEvent.click(await within(panel()).findByRole("button", { name: "Export PDF" }, WAIT));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("every page will say OUT OF DATE");
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalled(), WAIT);
    const [name, bytes] = savePdf.mock.calls[0] ?? [];
    expect(name).toBe("B1-calc-sheet.pdf");
    expect(new TextDecoder().decode(bytes)).toBe("%PDF-1.4 beam");
    expect(pdfBodies[0]).toMatchObject({ detail: "standard" });
  });
});
