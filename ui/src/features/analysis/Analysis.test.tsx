// Analyse and re-run out-of-date (spec 17 step 2c), against the recorded engine session
// (analysis-session.json, engine/tests/api/test_ui_fixture_analysis.py): one storey with
// C1, C2 and B1 (two warnings). Every request the UI sends must be a recorded one.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installAnalysisReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { useValidationStore } from "../validation/validationStore";
import { useAnalysisStore } from "./analysisStore";
import { NOTHING_STALE_REASON, RUNNING_REASON } from "./useAnalyseActions";
import { openRibbonTab } from "../../test/tabs";

let engine: ReturnType<typeof installAnalysisReplay>;
const WAIT = { timeout: 4000 };

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useValidationStore.getState().clear();
  useAnalysisStore.getState().reset();
  useAppSettingsStore.setState({ open: false });
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  useAnalysisStore.getState().reset();
  uninstallFakeProjectEngine();
});

/** The recorded project after step `from`; the model check runs on open. */
async function openAt(from: string) {
  engine = installAnalysisReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).not.toBeNull());
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
}

const actions = () => screen.getByRole("toolbar", { name: "Model actions" });
const action = (name: string) => within(actions()).getByRole("button", { name });
const statusBar = () => screen.getByRole("contentinfo");
const jobRoutes = () =>
  engine.calls
    .filter((c) => c.path.startsWith("/api/v1/jobs/"))
    .map((c) => `${c.method} ${c.path}`);
const reasonOf = (element: HTMLElement) =>
  document.getElementById(element.getAttribute("aria-describedby") ?? "")?.textContent;

describe("Analyse", () => {
  it("runs the job, refreshes the model and shows the engine's summary", async () => {
    await openAt("b1");
    expect(statusBar()).toHaveTextContent("⟳ 0 out of date");
    fireEvent.click(action("Analyse"));
    await waitFor(
      () => expect(statusBar()).toHaveTextContent("Analysed 3 elements · 2 warnings"),
      WAIT,
    );
    expect(jobRoutes()).toEqual(["POST /api/v1/jobs/analyse", "GET /api/v1/jobs/J1"]);
    // the view is read again: statuses come from the engine's stored results
    const results = useProjectStore.getState().opened?.project.results ?? [];
    expect(results.map((r) => [r.element_id, r.status]).sort()).toEqual([
      ["B1", "not_designed"],
      ["C1", "not_designed"],
      ["C2", "not_designed"],
    ]);
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});

describe("Re-run out-of-date", () => {
  it("counts the stale results, waits for a fresh model check, then re-runs only them", async () => {
    await openAt("view-after-run");
    expect(reasonOf(action("Re-run out-of-date"))).toBe(NOTHING_STALE_REASON);
    await act(() =>
      useGridsStoreysStore
        .getState()
        .command({ type: "set_property", ids: ["C1"], field: "b_mm", value: 300 }),
    );
    expect(statusBar()).toHaveTextContent("⟳ 3 out of date");
    expect(reasonOf(action("Re-run out-of-date"))).toBe(
      "The model changed since the last check: validate again",
    );
    fireEvent.click(action("Validate"));
    await waitFor(() => expect(action("Re-run out-of-date")).toBeEnabled());
    fireEvent.click(action("Re-run out-of-date"));
    await waitFor(
      () => expect(statusBar()).toHaveTextContent("Analysed 3 elements · 2 warnings"),
      WAIT,
    );
    expect(jobRoutes()).toEqual(["POST /api/v1/jobs/rerun-stale", "GET /api/v1/jobs/J2"]);
    expect(statusBar()).toHaveTextContent("⟳ 0 out of date");
  });
});

describe("a running job", () => {
  it("shows the engine's progress line with Cancel, blocks both actions, and cancels", async () => {
    await openAt("view-after-rerun");
    fireEvent.click(action("Analyse"));
    const line = await screen.findByRole("status", { name: "Analysis" });
    await waitFor(() => expect(line).toHaveTextContent("Analysing L3 (2/4)"), WAIT);
    expect(reasonOf(action("Analyse"))).toBe(RUNNING_REASON);
    expect(reasonOf(action("Re-run out-of-date"))).toBe(RUNNING_REASON);
    fireEvent.click(within(line).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("status", { name: "Analysis" })).toBeNull());
    expect(jobRoutes()).toContain("POST /api/v1/jobs/J3/cancel");
    expect(action("Analyse")).toBeEnabled();
  });

  it("a failed job goes to Messages, with no summary", async () => {
    await openAt("cancel");
    fireEvent.click(action("Analyse"));
    await waitFor(() => expect(useErrorStore.getState().errors).toHaveLength(1), WAIT);
    const [error] = useErrorStore.getState().errors;
    expect([error?.source, error?.message]).toEqual([
      "Analysis",
      "B1: end at N2 is not supported by a column, wall or beam",
    ]);
    expect(statusBar()).toHaveTextContent("Messages 1");
    expect(screen.queryByRole("status", { name: "Analysis" })).toBeNull();
  });
});

describe("a design-basis change after a run", () => {
  it("marks the analysed results and the plan reads the view again (amber)", async () => {
    await openAt("job-failed");
    act(() => useAppSettingsStore.getState().setOpen(true));
    const field = await screen.findByLabelText("Concrete unit weight (empty: design code default)");
    fireEvent.change(field, { target: { value: "24.5" } });
    fireEvent.blur(field);
    await waitFor(() =>
      expect(engine.calls.map((c) => c.path)).toContain("/api/v1/project/settings"),
    );
    act(() => useAppSettingsStore.getState().setOpen(false));
    await waitFor(() => expect(statusBar()).toHaveTextContent("⟳ 3 out of date"), WAIT);
    await waitFor(() => {
      const view = useGridsStoreysStore.getState().view;
      expect(view?.columns.map((c) => c.status)).toEqual(["out_of_date", "out_of_date"]);
      expect(view?.beams.map((b) => b.status)).toEqual(["out_of_date"]);
    }, WAIT);
    const after = engine.calls.map((c) => `${c.method} ${c.path}`);
    const settings = after.lastIndexOf("POST /api/v1/project/settings");
    expect(after.slice(settings)).toContain("GET /api/v1/project/grids-storeys");
  });
});

describe("the Analysis ribbon", () => {
  it("has the same live Analyse and Re-run commands", async () => {
    await openAt("b1");
    openRibbonTab("Analysis");
    const ribbon = screen.getByRole("toolbar", { name: "Analysis tools" });
    expect(within(ribbon).getByRole("button", { name: /^Analyse/ })).toBeEnabled();
    expect(reasonOf(within(ribbon).getByRole("button", { name: /^Re-run out-of-date/ }))).toBe(
      NOTHING_STALE_REASON,
    );
  });
});
