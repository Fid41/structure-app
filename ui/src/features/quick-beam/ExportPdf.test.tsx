import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import structuralguide from "../../api/generated/fixtures/quick-beam-structuralguide.json";
import { AppProviders } from "../../test/AppProviders";
import type { FilesBridge } from "../files/bridge";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import type { QuickBeamRequest, QuickBeamResponse } from "./formModel";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { resetQuickBeamStore, useQuickBeamStore } from "./quickBeamStore";

// Recorded engine response (engine/tests/api/test_ui_fixtures.py keeps it current).
const CALC_SHEET_URL = "http://127.0.0.1:50123/api/v1/reports/calc-sheet";
const PDF = new TextEncoder().encode("%PDF-1.4 calc sheet");

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>;
let savePdf: ReturnType<typeof vi.fn<FilesBridge["savePdf"]>>;

function respondWith(response: () => Response): void {
  fetchMock.mockImplementation((input) =>
    Promise.resolve(
      String(input) === CALC_SHEET_URL
        ? response()
        : new Response(JSON.stringify({ status: "ok", version: "test" }), { status: 200 }),
    ),
  );
}

function calcSheetBodies(): unknown[] {
  return fetchMock.mock.calls
    .filter(([input]) => String(input) === CALC_SHEET_URL)
    .map(([, init]) => JSON.parse(String(init?.body)) as unknown);
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 14, 9, 30));
  // A shown quick beam result is on the Calculations tab (a submit opens it).
  useLayoutStore.setState({ ...LAYOUT_DEFAULTS, dockTab: "calc" });
  resetQuickBeamStore();
  resetErrorStore();
  useQuickBeamStore.setState({
    result: structuralguide.response as QuickBeamResponse,
    resultRequest: structuralguide.request as QuickBeamRequest,
  });
  window.localStorage.clear();
  window.engine = { getConnection: () => Promise.resolve({ port: 50123, token: "abc" }) };
  savePdf = vi.fn<FilesBridge["savePdf"]>(() =>
    Promise.resolve({ saved: true, path: "D:/jobs/B1-calc-sheet.pdf" }),
  );
  window.files = { savePdf, saveCsv: vi.fn() };
  fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetchMock);
  respondWith(() => new Response(PDF, { status: 200 }));
});

afterEach(() => {
  delete window.engine;
  delete window.files;
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function openExport(): HTMLElement {
  render(<AppShell />, { wrapper: AppProviders });
  fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
  return screen.getByRole("dialog", { name: "Export calc sheet" });
}

function type(dialog: HTMLElement, label: string, value: string): void {
  fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
}

describe("Export PDF", () => {
  it("sends the shown result's request with the header and saves the engine's bytes", async () => {
    const dialog = openExport();
    expect(within(dialog).getByLabelText("Date")).toHaveValue("2026-11-14");
    type(dialog, "Job No.", "J-0001");
    type(dialog, "Project", "Reference beam");
    type(dialog, "Made by", "A. Engineer");
    fireEvent.change(within(dialog).getByLabelText("Detail"), { target: { value: "full" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));

    await waitFor(() => expect(savePdf).toHaveBeenCalledTimes(1));
    expect(calcSheetBodies()).toEqual([
      {
        beam: structuralguide.request,
        header: {
          job_number: "J-0001",
          project: "Reference beam",
          made_by: "A. Engineer",
          checked_by: "",
          date: "2026-11-14",
          revision: "",
          company: "",
        },
        detail: "full",
      },
    ]);
    const [name, bytes] = savePdf.mock.calls[0] ?? [];
    expect(name).toBe("B1-calc-sheet.pdf");
    expect(Array.from(bytes ?? [])).toEqual(Array.from(PDF));
    expect(await screen.findByText("Saved to D:/jobs/B1-calc-sheet.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a successful export clears earlier export errors", async () => {
    useErrorStore.getState().report("Export PDF", "PDF not exported: earlier failure");
    useErrorStore.getState().report("Quick beam", "unrelated");
    const dialog = openExport();
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual(["unrelated"]),
    );
  });

  it("defaults to the standard detail level", async () => {
    const dialog = openExport();
    expect(within(dialog).getByLabelText("Detail")).toHaveValue("standard");
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalledTimes(1));
    expect(calcSheetBodies()).toEqual([expect.objectContaining({ detail: "standard" })]);
  });

  it("exports the shown result even after the form changed, and says so", async () => {
    useQuickBeamStore.getState().edit({ ...useQuickBeamStore.getState().values, h_mm: 900 });
    const dialog = openExport();
    expect(within(dialog).getByRole("status")).toHaveTextContent("the PDF is of the shown result");
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalledTimes(1));
    expect(calcSheetBodies()).toEqual([expect.objectContaining({ beam: structuralguide.request })]);
  });

  it("keeps the header for the next export in the session", async () => {
    let dialog = openExport();
    type(dialog, "Job No.", "J-0002");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
    dialog = screen.getByRole("dialog", { name: "Export calc sheet" });
    expect(within(dialog).getByLabelText("Job No.")).toHaveValue("J-0002");
  });

  it("closes without a toast when the save dialog is cancelled", async () => {
    savePdf.mockResolvedValue({ saved: false });
    const dialog = openExport();
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByText(/Saved to/)).not.toBeInTheDocument();
  });

  it("closes the dialog and shows the engine's message in the Errors panel", async () => {
    respondWith(
      () => new Response(JSON.stringify({ detail: "beam is unstable" }), { status: 422 }),
    );
    const dialog = openExport();
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    const errors = await screen.findByRole("list", { name: "Errors" });
    expect(errors).toHaveTextContent("Export PDF");
    expect(errors).toHaveTextContent("PDF not exported: beam is unstable");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(savePdf).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
    expect(
      within(screen.getByRole("dialog", { name: "Export calc sheet" })).getByLabelText("Date"),
    ).toHaveValue("2026-11-14");
  });

  it("explains that saving needs the desktop app outside Electron", async () => {
    delete window.files;
    const dialog = openExport();
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    expect(await screen.findByRole("list", { name: "Errors" })).toHaveTextContent(
      "PDF not exported: Saving files needs the desktop app",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
