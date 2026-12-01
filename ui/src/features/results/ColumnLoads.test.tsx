// The Column loads table on the Results tab (spec 17 step 4, 17b-2), against the recorded
// engine session (analysis-session.json): C1 and C2 under B1 on "Ground". Every value is the
// engine's text; the CSV is the engine's bytes, saved through the desktop bridge.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installAnalysisReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openTab } from "../../test/tabs";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import type { FilesBridge } from "../files/bridge";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useColumnLoadsStore } from "./columnLoadsStore";

const CSV = new Uint8Array([0xef, 0xbb, 0xbf, ...new TextEncoder().encode("Column loads\r\n")]);
const WAIT = { timeout: 4000 };
let saveCsv: ReturnType<typeof vi.fn<FilesBridge["saveCsv"]>>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useSelectionStore.getState().clear();
  useColumnLoadsStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
  saveCsv = vi.fn<FilesBridge["saveCsv"]>(() =>
    Promise.resolve({ saved: true, path: "D:/jobs/loads.csv" }),
  );
  window.files = { savePdf: vi.fn(), saveCsv };
});

afterEach(() => {
  delete window.files;
  uninstallFakeProjectEngine();
});

async function openAt(from: string) {
  installAnalysisReplay(from);
  // the CSV is bytes, not a recorded JSON answer
  const replay = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    new URL(String(input)).pathname.endsWith("/column-loads.csv")
      ? Promise.resolve(new Response(CSV))
      : replay(input, init),
  );
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  await act(() => useGridsStoreysStore.getState().refresh());
  openTab("Results");
}

const page = () => screen.getByRole("region", { name: "Column loads" });
const rowOf = (id: string) =>
  within(page())
    .getAllByRole("row")
    .find((r) => within(r).queryAllByRole("cell")[0]?.textContent?.startsWith(id)) as HTMLElement;

describe("column loads", () => {
  it("before a run says to analyse", async () => {
    await openAt("load");
    await waitFor(() => expect(page()).toHaveTextContent("No analysis yet"), WAIT);
  });

  it("lists each base with the engine's values, Qk used and working", async () => {
    await openAt("view-after-run");
    await waitFor(() => expect(within(page()).getAllByRole("row")).toHaveLength(3), WAIT);
    expect(page()).toHaveTextContent("BS 8110 Amd 3");
    expect(page()).toHaveTextContent("Imposed load reduction: On");
    expect(page()).toHaveTextContent("Wind combinations are added in spec 16");
    const header = within(page()).getByRole("columnheader", { name: /ULS 1: dead \+ imposed/ });
    expect(header).toHaveTextContent("uses Qk,reduced");
    const cells = within(rowOf("C1"))
      .getAllByRole("cell")
      .map((c) => c.textContent);
    expect(cells).toEqual([
      "C1",
      "Ground",
      "–",
      "11.9",
      "0.0",
      "0.0",
      "16.71.4 × Gk + 1.6 × Qk,reduced = 1.4 × 11.9 + 1.6 × 0.0",
    ]);
  });

  it("a row click selects the element everywhere; a selection marks its row", async () => {
    await openAt("view-after-run");
    await waitFor(() => expect(rowOf("C2")).toBeDefined(), WAIT);
    fireEvent.click(rowOf("C2"));
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C2"]);
    expect(rowOf("C2")).toHaveAttribute("aria-selected", "true");
    act(() => useSelectionStore.getState().select(["element:C1"]));
    expect(rowOf("C1")).toHaveAttribute("aria-selected", "true");
    expect(rowOf("C2")).toHaveAttribute("aria-selected", "false");
  });

  it("marks rows out of date after an edit", async () => {
    await openAt("edit");
    await waitFor(() => expect(rowOf("C1")).toHaveTextContent("Out of date"), WAIT);
    expect(rowOf("C2")).toHaveTextContent("Out of date");
  });

  it("exports the engine's CSV through the desktop bridge", async () => {
    await openAt("view-after-run");
    fireEvent.click(within(page()).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saveCsv).toHaveBeenCalled(), WAIT);
    expect(saveCsv).toHaveBeenCalledWith("Untitled project-column-loads.csv", CSV);
    expect(await screen.findByText("Saved to D:/jobs/loads.csv")).toBeInTheDocument();
  });

  it("a failed save goes to Messages", async () => {
    await openAt("view-after-run");
    saveCsv.mockRejectedValueOnce(new Error("disk full"));
    fireEvent.click(within(page()).getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(useErrorStore.getState().errors).toHaveLength(1), WAIT);
    expect(useErrorStore.getState().errors[0]).toMatchObject({
      source: "Column loads",
      message: "disk full",
    });
  });
});
