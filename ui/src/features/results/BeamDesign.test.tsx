// Designing the building's beams in the app (spec 18 step 2b-1), against the recorded engine
// session (design-session.json): B1 230 × 250 fails, its "Increase h" suggestion is applied,
// Re-run designs it again and it passes. Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installDesignReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAppSettingsStore } from "../settings/appSettings";
import { useAnalysisStore } from "../analysis/analysisStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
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
    // B1, B2 and the 230 × 230 column C1 under B1's 78 kN·m (columns designed since 20-2a)
    expect(statusBar()).toHaveTextContent("✗ Fails 3");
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
      name: /^Increase h from 250 to 325/,
    });
    fireEvent.click(increase[0] as HTMLElement);
    await waitFor(() => expect(panel()).toHaveTextContent("Out of date: inputs changed"), WAIT);
    const sent = engine.edits().filter((c) => c.path === "/api/v1/commands");
    expect(sent.at(-1)?.body).toEqual({
      type: "set_property",
      ids: ["B1"],
      field: "h_mm",
      value: 325,
    });
    expect(await screen.findByText(/Applied: Increase h from 250 to 325/)).toBeInTheDocument();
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

describe("the Beams table", () => {
  it("lists the designed beams with the engine's texts, selects and exports CSV", async () => {
    await openAt("view-after-design");
    const csv = new Uint8Array([0xef, 0xbb, 0xbf, 66]);
    const saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
      Promise.resolve({ saved: true, path: "D:/beams.csv" }),
    );
    window.files = { savePdf, saveCsv };
    const replay = globalThis.fetch;
    vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
      new URL(String(input)).pathname.endsWith("/beams.csv")
        ? Promise.resolve(new Response(csv))
        : replay(input, init),
    );
    openTab("Results");
    fireEvent.click(screen.getByRole("button", { name: "Beams" }));
    const table = await screen.findByRole("region", { name: "Beams" }, WAIT);
    const rows = await within(table).findAllByRole("row", {}, WAIT);
    const b1 = rows.find((r) => r.textContent?.startsWith("B1")) as HTMLElement;
    expect(b1).toHaveTextContent("B1+B2");
    expect(b1).toHaveTextContent("230×250");
    expect(b1).toHaveTextContent("✗ Fail");
    fireEvent.click(b1);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:B1"]);
    expect(b1).toHaveAttribute("aria-selected", "true");
    fireEvent.click(within(table).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv.mock.calls[0]?.[0]).toBe("Untitled project-beams.csv");
  });
});

describe("the engineer's choices", () => {
  it("typed bars and link legs in Properties send the recorded edits; empty is Auto", async () => {
    await openAt("view-after-rerun");
    act(() => useLayoutStore.setState({ dockTab: "properties", calcChosen: false }));
    select("B2");
    const props = await screen.findByRole("region", { name: "Properties" });
    const bottom = () => within(props).getByLabelText("Bottom bars");
    expect(bottom()).toHaveValue(""); // Auto
    const type = (text: string) => {
      fireEvent.change(bottom(), { target: { value: text } });
      fireEvent.blur(bottom());
    };
    // a label the engine refuses: its message goes to Messages, the field shows Auto again
    type("3Y14");
    await waitFor(
      () =>
        expect(
          useErrorStore
            .getState()
            .errors.map((e) => e.message)
            .join(),
        ).toContain("bar size 14"),
      WAIT,
    );
    await waitFor(() => expect(bottom()).toHaveValue(""), WAIT);
    // two layers typed without spaces; the field then shows the engine's text
    type("3Y25/2Y16");
    await waitFor(
      () =>
        expect(lastCommand()).toEqual({
          type: "set_property",
          ids: ["B2"],
          field: "bars",
          value: { bottom: "3Y25/2Y16", top_start: null, top_end: null },
        }),
      WAIT,
    );
    await waitFor(() => expect(bottom()).toHaveValue("3Y25 / 2Y16 (2 layers)"), WAIT);
    fireEvent.change(within(props).getByLabelText("Link legs"), { target: { value: "3" } });
    await waitFor(
      () => expect(lastCommand()).toMatchObject({ field: "link_legs", value: 3 }),
      WAIT,
    );
    type("");
    await waitFor(
      () =>
        expect(lastCommand()).toEqual({
          type: "set_property",
          ids: ["B2"],
          field: "bars",
          value: { bottom: null, top_start: null, top_end: null },
        }),
      WAIT,
    );
  });

  it("beam detailing in Settings → This project goes through the project settings", async () => {
    await openAt("bars-b2-auto");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const settings = await screen.findByRole("dialog", { name: "Settings" });
    fireEvent.change(within(settings).getByLabelText("Link size"), { target: { value: "8" } });
    await waitFor(() => {
      const sent = engine.edits().filter((c) => c.path === "/api/v1/project/settings");
      expect(sent.at(-1)?.body).toMatchObject({
        settings: { beam_detailing: { link_diameter_mm: 8 } },
      });
    }, WAIT);
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});

const lastCommand = () =>
  engine
    .edits()
    .filter((c) => c.path === "/api/v1/commands")
    .at(-1)?.body;
