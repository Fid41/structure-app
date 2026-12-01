// The selected element's analysis trace in the Calculations panel (spec 17 step 4, 17b-1),
// against the recorded engine session (analysis-session.json): C1 and C2 under beam B1 on
// storey "Ground" (id S1). Every value shown is the engine's text.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installAnalysisReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore } from "../validation/validationStore";
import { useTraceStore } from "./traceStore";

let engine: ReturnType<typeof installAnalysisReplay>;
const WAIT = { timeout: 4000 };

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
  useSelectionStore.getState().clear();
  useTraceStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

async function openAt(from: string) {
  engine = installAnalysisReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  // the opened project as the engine has it (the fake project engine opens an empty one)
  await act(() => useGridsStoreysStore.getState().refresh());
}

const panel = () => screen.getByRole("complementary", { name: "Calc panel" });
const select = (...ids: string[]) =>
  act(() => useSelectionStore.getState().select(ids.map((id) => `element:${id}`)));
const traceReads = () =>
  engine.calls.filter((c) => c.path.startsWith("/api/v1/results/")).map((c) => c.path);

describe("element trace", () => {
  it("before a run says to analyse", async () => {
    await openAt("load");
    select("C1");
    await waitFor(() => expect(panel()).toHaveTextContent("No analysis yet"), WAIT);
    expect(traceReads()).toEqual(["/api/v1/results/C1/trace"]);
  });

  it("shows the column's takedown by storey with the engine's text", async () => {
    await openAt("view-after-run");
    select("C1");
    const takedown = await within(panel()).findByRole("region", { name: "Takedown" }, WAIT);
    expect(panel()).toHaveTextContent("C1");
    expect(panel()).toHaveTextContent("Column");
    expect(panel()).not.toHaveTextContent("Out of date");
    fireEvent.click(within(takedown).getByRole("button", { name: /Takedown/ }));
    // storey id S1 shown by its name
    expect(within(takedown).getByText("Ground")).toBeInTheDocument();
    expect(takedown).toHaveTextContent("From B1 support A: B1 self-weight (Gk)");
    expect(takedown).toHaveTextContent("Base reaction on the foundation: Gk");
    expect(takedown).toHaveTextContent("= 11.9 kN");
  });

  it("shows a beam's loads and analysis groups", async () => {
    await openAt("view-after-run");
    select("B1");
    await within(panel()).findByRole("region", { name: "Loads" }, WAIT);
    expect(within(panel()).getByRole("region", { name: "Analysis" })).toBeInTheDocument();
  });

  it("marks the trace out of date after an edit", async () => {
    await openAt("edit");
    select("C1");
    await waitFor(() => expect(panel()).toHaveTextContent("Out of date"), WAIT);
    expect(within(panel()).getByRole("region", { name: "Takedown" })).toBeInTheDocument();
  });

  it("several elements or Quick Design show the quick beam panel", async () => {
    await openAt("view-after-run");
    select("C1", "C2");
    expect(panel()).toHaveTextContent("Select an element to see its calculations.");
    select("C1");
    await within(panel()).findByRole("region", { name: "Takedown" }, WAIT);
    act(() => useLayoutStore.getState().setMainView("quickBeam"));
    expect(panel()).toHaveTextContent("Select an element to see its calculations.");
  });
});
