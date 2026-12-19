// The bar bending schedule page (spec 25 step 3b), against the recorded engine session
// (bbs-session.json): the designed one-bay frame on pads; the whole schedule, Ground beams,
// the foundations, CSV, PDF, wastage 5 %, B1 deepened (out of date), a new beam B5 without a
// design (refused unless the filter leaves it out). Every request the UI sends must be a
// recorded one: the printed text is the engine's.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../api/generated/schema";
import { AppProviders } from "../../test/AppProviders";
import { BBS_STEPS, RECORDED_PATH, installBbsReplay, recorded } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { useAnalysisStore } from "../analysis/analysisStore";
import { resetErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useBbsStore } from "./bbsStore";

type ModelResponse = components["schemas"]["ModelResponse"];
type Schedule = components["schemas"]["BbsOut"];
const WAIT = { timeout: 4000 };
const SHEET = useQuickBeamStore.getState().sheet;
let engine: ReturnType<typeof installBbsReplay>;
let saveCsv: ReturnType<typeof vi.fn<FilesBridge["saveCsv"]>>;
let savePdf: ReturnType<typeof vi.fn<FilesBridge["savePdf"]>>;

beforeEach(() => {
  useLayoutStore.setState({ ...LAYOUT_DEFAULTS });
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useAnalysisStore.getState().reset();
  useSelectionStore.getState().clear();
  useBbsStore.getState().reset();
  useQuickBeamStore.getState().setSheet(SHEET);
  useBbsStore.getState().setRefs({ schedule_ref: "", drawing_ref: "" });
  useAppSettingsStore.getState().setOpen(false);
  installFakeProjectEngine().addFile(RECORDED_PATH);
  saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
    Promise.resolve({ saved: true, path: "D:/bbs.csv" }),
  );
  savePdf = vi.fn<FilesBridge["savePdf"]>(() =>
    Promise.resolve({ saved: true, path: "D:/bbs.pdf" }),
  );
  window.files = { savePdf, saveCsv };
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  delete window.files;
  uninstallFakeProjectEngine();
});

function modelAfter(from: string): ModelResponse {
  const upTo = BBS_STEPS.findIndex((s) => s.name === from);
  const models = BBS_STEPS.slice(0, upTo + 1)
    .map((s) => s.response as Partial<ModelResponse>)
    .filter((r): r is ModelResponse => r.project !== undefined && r.history !== undefined);
  const last = models.at(-1);
  if (last === undefined) throw new Error(`no model response by ${from}`);
  return last;
}

/** The project as recorded after step `from`, on the Reports tab. */
async function openAt(from: string) {
  engine = installBbsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  const { path, project, code_label, history } = modelAfter(from);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  openTab("Reports");
  return view;
}

const page = () => screen.getByRole("region", { name: "Bar bending schedule" });
const schedule = (name: string) => recorded(name, BBS_STEPS).response as Schedule;
const group = (name: string) => within(page()).getByRole("group", { name });
const rowsText = () =>
  within(page())
    .getAllByRole("row")
    .slice(1)
    .map((r) =>
      within(r)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    );

describe("the bar bending schedule page", () => {
  it("opens on the Reports tab with the engine's rows and totals", async () => {
    await openAt("view-after-design");
    const whole = schedule("bbs");
    await waitFor(() => expect(rowsText()).toEqual(whole.rows.map((r) => r.cells)), WAIT);
    for (const t of whole.totals) expect(page()).toHaveTextContent(`${t.label}${t.value}`);
    expect(page()).toHaveTextContent(whole.code_label);
    expect(page()).not.toHaveTextContent("OUT OF DATE");
    expect(page()).not.toHaveTextContent("Partial schedule");
  });

  it("filters by storey and member type with the engine's partial schedule", async () => {
    await openAt("view-after-design");
    await waitFor(() => expect(rowsText().length).toBeGreaterThan(0), WAIT);
    fireEvent.click(within(group("Storeys")).getByLabelText("Foundations"));
    for (const t of ["Slabs", "Columns", "Foundations"])
      fireEvent.click(within(group("Members")).getByLabelText(t));
    const beams = schedule("bbs-ground-beams");
    await waitFor(() => expect(page()).toHaveTextContent("Partial schedule: Ground – beams"), WAIT);
    expect(rowsText()).toEqual(beams.rows.map((r) => r.cells));
    fireEvent.click(within(page()).getByRole("button", { name: "All" }));
    await waitFor(() => expect(page()).not.toHaveTextContent("Partial schedule"), WAIT);
  });

  it("a row selects its members everywhere", async () => {
    await openAt("view-after-design");
    const whole = schedule("bbs");
    await waitFor(() => expect(rowsText().length).toBe(whole.rows.length), WAIT);
    const k = whole.rows.findIndex((r) => r.member_type === "beam");
    const row = within(page()).getAllByRole("row")[k + 1];
    if (!row) throw new Error("no beam row");
    fireEvent.click(row);
    const ids = whole.rows[k]?.member_ids ?? [];
    expect(useSelectionStore.getState().selectedIds).toEqual(ids.map((id) => `element:${id}`));
    expect(row).toHaveAttribute("aria-selected", "true");
  });

  it("exports the engine's CSV and the PDF with the BS 8666 header", async () => {
    await openAt("view-after-design");
    await waitFor(() => expect(rowsText().length).toBeGreaterThan(0), WAIT);
    fireEvent.click(within(page()).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv.mock.calls[0]?.[0]).toBe("Untitled project-bbs.csv");
    fireEvent.click(within(page()).getByRole("button", { name: "Export PDF" }));
    const dialog = await screen.findByRole("dialog", { name: "Export bar bending schedule" });
    const type = (label: string, value: string) =>
      fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
    type("Schedule ref", "BBS-001");
    type("Drawing ref", "S-201");
    type("Project / site", "Hotel, site A");
    type("Rev.", "P1");
    type("Date", "2026-12-18");
    type("Checked by", "Q");
    fireEvent.click(within(dialog).getByRole("button", { name: "Export" }));
    await waitFor(() => expect(savePdf).toHaveBeenCalled(), WAIT);
    expect(savePdf.mock.calls[0]?.[0]).toBe("Untitled project-bbs.pdf");
    const sent = engine.edits().find((c) => c.path === "/api/v1/results/bbs.pdf");
    expect(sent?.body).toEqual(recorded("bbs-pdf", BBS_STEPS).body);
  });

  it("an out-of-date schedule shows the line and the PDF dialog warns", async () => {
    await openAt("deepen-b1");
    await waitFor(() => expect(page()).toHaveTextContent("OUT OF DATE – NOT FOR CUTTING"), WAIT);
    expect(schedule("bbs-stale").out_of_date).toBe(true);
    fireEvent.click(within(page()).getByRole("button", { name: "Export PDF" }));
    const dialog = await screen.findByRole("dialog", { name: "Export bar bending schedule" });
    expect(dialog).toHaveTextContent("Every page will say OUT OF DATE – NOT FOR CUTTING");
  });

  it("shows the engine's refusal, and a filter leaving the undesigned beam out works", async () => {
    await openAt("add-b5");
    await waitFor(
      () => expect(page()).toHaveTextContent("Schedule not available: B5 has no stored design"),
      WAIT,
    );
    expect(within(page()).getByRole("button", { name: "Export CSV" })).toBeDisabled();
    fireEvent.click(within(group("Storeys")).getByLabelText("Ground"));
    const only = schedule("bbs-refused-foundations");
    await waitFor(() => expect(rowsText()).toEqual(only.rows.map((r) => r.cells)), WAIT);
    expect(page()).not.toHaveTextContent("Schedule not available");
  });

  it("wastage is set in Settings and only the mass totals change", async () => {
    await openAt("bbs-pdf");
    await waitFor(() => expect(rowsText().length).toBeGreaterThan(0), WAIT);
    act(() => useAppSettingsStore.getState().setOpen(true));
    const field = await screen.findByLabelText("Bar schedule wastage (mass totals only)");
    fireEvent.change(field, { target: { value: "5" } });
    fireEvent.blur(field);
    const sent = () => engine.edits().find((c) => c.path === "/api/v1/project/settings");
    await waitFor(() => expect(sent()).toBeDefined(), WAIT);
    expect(sent()?.body).toEqual(recorded("settings-wastage", BBS_STEPS).body);
    act(() => useAppSettingsStore.getState().setOpen(false));
    const wasted = schedule("bbs-wastage");
    const line = wasted.totals.find((t) => t.label === "Wastage");
    await waitFor(() => expect(page()).toHaveTextContent(`Wastage${line?.value ?? "?"}`), WAIT);
    expect(rowsText()).toEqual(wasted.rows.map((r) => r.cells));
  });
});
