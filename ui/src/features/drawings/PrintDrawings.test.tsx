// The print dialog (spec 26 step 3, unit 6.5c-2), against the recorded drawings session
// (drawings-session.json): every drawing checked on the paper by the engine; default ticks by
// where it was opened (founder); the clash warning; the paper size for the session; the
// export request and file name; the Status select.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../api/generated/schema";
import { AppProviders } from "../../test/AppProviders";
import {
  DRAWINGS_STEPS,
  RECORDED_PATH,
  installDrawingsReplay,
  recorded,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab, ribbonCommand } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
import { resetErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useDrawingsStore } from "./drawingsStore";
import { printFileName, usePrintStore } from "./printStore";

type ModelResponse = components["schemas"]["ModelResponse"];
const WAIT = { timeout: 4000 };
let replay: ReturnType<typeof installDrawingsReplay>;
let savePdf: ReturnType<typeof vi.fn<FilesBridge["savePdf"]>>;
let saveDxf: ReturnType<typeof vi.fn<NonNullable<FilesBridge["saveDxf"]>>>;
let saveZip: ReturnType<typeof vi.fn<NonNullable<FilesBridge["saveZip"]>>>;

beforeEach(() => {
  useLayoutStore.setState({ ...LAYOUT_DEFAULTS });
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useAnalysisStore.getState().reset();
  useSelectionStore.getState().clear();
  useDrawingsStore.getState().reset();
  usePrintStore.setState({ open: false, paper: "A3" });
  installFakeProjectEngine().addFile(RECORDED_PATH);
  savePdf = vi.fn<FilesBridge["savePdf"]>(() =>
    Promise.resolve({ saved: true, path: "D:/drawings.pdf" }),
  );
  saveDxf = vi.fn<NonNullable<FilesBridge["saveDxf"]>>(() =>
    Promise.resolve({ saved: true, path: "D:/B1.dxf" }),
  );
  saveZip = vi.fn<NonNullable<FilesBridge["saveZip"]>>(() =>
    Promise.resolve({ saved: true, path: "D:/drawings.zip" }),
  );
  window.files = { savePdf, saveCsv: vi.fn(), saveDxf, saveZip };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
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
async function openAt(from: string) {
  replay = installDrawingsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  const { path, project, code_label, history } = modelAfter(from);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  openTab("Drawings");
  await waitFor(() => expect(useDrawingsStore.getState().drawing).not.toBeNull(), WAIT);
}

const dialog = () => screen.getByRole("dialog", { name: "Print drawings" });
const box = (title: string) => within(dialog()).getByRole("checkbox", { name: title });
const checks = () => replay.calls.filter((c) => c.path.endsWith("/print-check"));
const title = (id: string) =>
  (
    recorded("drawings", DRAWINGS_STEPS).response as { drawings: { id: string; title: string }[] }
  ).drawings.find((d) => d.id === id)?.title ?? id;

describe("print dialog", () => {
  it("from Detailing | Sheets: the open drawing ticked, every drawing checked, clashes warned", async () => {
    await openAt("move-label-beam");
    fireEvent.click(ribbonCommand("Detailing", "Print drawings…"));
    await within(dialog()).findByText(/sheets? on A3/, undefined, WAIT);
    expect(checks().map((c) => c.body)).toEqual([
      recorded("print-check-clash", DRAWINGS_STEPS).body,
    ]);
    // Only the drawing open on the sheet is ticked.
    const boxes = within(dialog()).getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.filter((b) => b.checked)).toHaveLength(1);
    expect(box(title("beam:B1"))).toBeChecked();
    expect(boxes.every((b) => !b.disabled)).toBe(true);
    // B1's label was dragged onto a figure: warned, not blocking.
    expect(within(dialog()).getByRole("status")).toHaveTextContent(
      /clash.*shown red on screen, not on paper/,
    );
    expect(within(dialog()).getByRole("button", { name: "Print to PDF" })).toBeEnabled();
    fireEvent.click(within(dialog()).getByRole("button", { name: "None" }));
    expect(within(dialog()).getByRole("button", { name: "Print to PDF" })).toBeDisabled();
    fireEvent.click(within(dialog()).getByRole("button", { name: "All" }));
    expect(boxes.filter((b) => b.checked)).toHaveLength(boxes.length);
  });

  it("from Reports | Export: every printable drawing ticked; a refusal disabled with the print's reason; prints", async () => {
    await openAt("status-construction-list");
    fireEvent.click(ribbonCommand("Reports", "Drawings PDF…"));
    await within(dialog()).findByText(/sheets? on A3/, undefined, WAIT);
    const b2 = box(title("beam:B2"));
    expect(b2).toBeDisabled();
    expect(b2).not.toBeChecked();
    expect(b2).toHaveAccessibleDescription(/out of date, so it cannot be printed FOR CONSTRUCTION/);
    for (const id of ["beam:B1", "slab:S1", "column:C1", "foundation:F1"])
      expect(box(title(id))).toBeChecked();
    fireEvent.click(b2); // a disabled row cannot be ticked
    expect(b2).not.toBeChecked();
    fireEvent.click(within(dialog()).getByRole("button", { name: "Print to PDF" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalled(), WAIT);
    const sent = replay.calls.filter((c) => c.path.endsWith("/drawings.pdf"));
    expect(sent.map((c) => c.body)).toEqual([recorded("print-pdf", DRAWINGS_STEPS).body]);
    expect(savePdf.mock.calls[0]?.[0]).toMatch(/ – drawings – \d{4}-\d{2}-\d{2}\.pdf$/);
    expect(await screen.findByText("Saved to D:/drawings.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Print drawings" })).toBeNull();
  });

  it("A4 checks again; the paper size lasts for the session", async () => {
    await openAt("scale-elevation-beam");
    fireEvent.click(ribbonCommand("Reports", "Drawings PDF…"));
    await within(dialog()).findByText(/sheets? on A3/, undefined, WAIT);
    fireEvent.change(within(dialog()).getByLabelText("Paper"), { target: { value: "A4" } });
    await within(dialog()).findByText(/sheets? on A4/, undefined, WAIT);
    expect(checks().map((c) => c.body)).toEqual([
      recorded("print-check", DRAWINGS_STEPS).body,
      recorded("print-check-a4", DRAWINGS_STEPS).body,
    ]);
    const a4 = recorded("print-check-a4", DRAWINGS_STEPS).response as {
      drawings: { drawing_id: string; printable: boolean }[];
    };
    for (const row of a4.drawings) {
      const b = box(title(row.drawing_id));
      expect(b, row.drawing_id).toHaveProperty("disabled", !row.printable);
      if (!row.printable) expect(b).not.toBeChecked();
    }
    fireEvent.click(within(dialog()).getByRole("button", { name: "Cancel" }));
    fireEvent.click(ribbonCommand("Detailing", "Print drawings…"));
    expect(within(dialog()).getByLabelText("Paper")).toHaveValue("A4");
  });

  it("the Drawing tab's Status select sends one command", async () => {
    await openAt("scale-elevation-beam");
    act(() => useDrawingsStore.getState().open("beam:B2"));
    const tab = await screen.findByRole("tabpanel", { name: "Drawing" }, WAIT);
    await waitFor(() => expect(within(tab).getByLabelText("Status")).toHaveValue("PRELIMINARY"));
    fireEvent.change(within(tab).getByLabelText("Status"), {
      target: { value: "FOR CONSTRUCTION" },
    });
    await waitFor(() =>
      expect(replay.edits().map((c) => c.body)).toContainEqual(
        recorded("status-construction", DRAWINGS_STEPS).body,
      ),
    );
  });
});

describe("DXF export (6.6)", () => {
  it("the dialog's Export DXF (ZIP)… sends the ticked drawings and saves the .zip", async () => {
    await openAt("status-construction-list");
    fireEvent.click(ribbonCommand("Reports", "Drawings PDF…"));
    await within(dialog()).findByText(/sheets? on A3/, undefined, WAIT);
    fireEvent.click(within(dialog()).getByRole("button", { name: "Export DXF (ZIP)…" }));
    await waitFor(() => expect(saveZip).toHaveBeenCalled(), WAIT);
    const sent = replay.calls.filter((c) => c.path.endsWith("/drawings.zip"));
    expect(sent.map((c) => c.body)).toEqual([recorded("print-zip", DRAWINGS_STEPS).body]);
    expect(saveZip.mock.calls[0]?.[0]).toMatch(/ – drawings – \d{4}-\d{2}-\d{2}\.zip$/);
    expect(await screen.findByText("Saved to D:/drawings.zip")).toBeInTheDocument();
  });

  it("Detailing | Sheets and the Drawing tab export the open drawing's DXF", async () => {
    await openAt("scale-elevation-beam");
    fireEvent.click(ribbonCommand("Detailing", "Export DXF…"));
    await waitFor(() => expect(saveDxf).toHaveBeenCalledTimes(1), WAIT);
    const asked = replay.calls.filter((c) => c.path.endsWith("/dxf"));
    expect(asked.map((c) => c.path)).toEqual([recorded("dxf-b1", DRAWINGS_STEPS).route]);
    expect(saveDxf.mock.calls[0]?.[0]).toMatch(
      new RegExp(` – ${title("beam:B1").replace(/[+()]/g, "\\$&")} – \\d{4}-\\d{2}-\\d{2}\\.dxf$`),
    );
    const tab = screen.getByRole("tabpanel", { name: "Drawing" });
    fireEvent.click(within(tab).getByRole("button", { name: "Export DXF…" }));
    await waitFor(() => expect(saveDxf).toHaveBeenCalledTimes(2), WAIT);
    // away from the Drawings page there is no open drawing to export
    openTab("Elements");
    const away = ribbonCommand("Detailing", "Export DXF…");
    expect(away).toBeDisabled();
    expect(away).toHaveAccessibleDescription("Open a drawing on the Drawings page");
  });
});

describe("print file name", () => {
  it("names the project and date, or the drawing when only one", () => {
    const day = new Date(2026, 11, 24);
    expect(printFileName("Block A", ["B1+B2", "S1"], day)).toBe(
      "Block A – drawings – 2026-12-24.pdf",
    );
    expect(printFileName("Block A", ["B1+B2"], day)).toBe("Block A – B1+B2 – 2026-12-24.pdf");
    expect(printFileName("", [], day)).toBe("project – drawings – 2026-12-24.pdf");
  });
});
