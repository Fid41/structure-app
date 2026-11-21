// Copy storey dialog (spec 10 step 5), against recorded engine responses
// (copy-storey-session.json): every dry run and the copy equal the recorded requests; the
// summary and skips printed are the engine's.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  COPY_STOREY_STEPS,
  RECORDED_PATH,
  installCopyStoreyReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import { resetErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useEditorStore } from "./editorStore";

let engine: ReturnType<typeof installCopyStoreyReplay>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetQuickBeamStore();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

async function openPlan(from: string) {
  engine = installCopyStoreyReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, COPY_STOREY_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
}

async function openDialog() {
  const tools = screen.getByRole("toolbar", { name: "Elements tools" });
  fireEvent.click(within(tools).getByRole("button", { name: "Copy storey…" }));
  return screen.findByRole("dialog", { name: "Copy storey" });
}

const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, COPY_STOREY_STEPS);
    return [step.method, step.route, step.body];
  });

async function sends(...names: string[]): Promise<void> {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}

const preview = (dialog: HTMLElement) =>
  within(dialog).getByRole("region", { name: "Copy preview" });

describe("copy storey", () => {
  it("each choice sends a dry run; the engine's summary and skips are shown; Copy is one undo", async () => {
    await openPlan("load");
    const dialog = await openDialog();
    // From the shown storey; the targets are the others, top-down.
    expect(within(dialog).getByRole("combobox", { name: "Copy from" })).toHaveValue("S1");
    expect(within(dialog).getAllByRole("checkbox")).toEqual([
      within(dialog).getByRole("checkbox", { name: "Second" }),
      within(dialog).getByRole("checkbox", { name: "First" }),
    ]);
    expect(within(dialog).getByRole("button", { name: "Copy" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "First" }));
    await sends("preview-first");
    await waitFor(() => expect(preview(dialog)).toHaveTextContent("9 copied"));
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "Second" }));
    await sends("preview-first", "preview-both");
    await waitFor(() =>
      expect(preview(dialog)).toHaveTextContent(
        "16 copied, 2 skipped: 1 overlaps, 1 no closed panel",
      ),
    );
    expect(
      within(preview(dialog))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["B1 on Second: overlaps B5", "S1 on Second: no closed panel"]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Copy" }));
    await sends("preview-first", "preview-both", "copy-both");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Copy storey" })).toBeNull());
    expect(
      await screen.findByText("Copy storey: 16 copied, 2 skipped: 1 overlaps, 1 no closed panel"),
    ).toBeInTheDocument();
    expect(useProjectStore.getState().opened?.history.undo_label).toBe(
      "Copy Ground to First, Second (16 elements)",
    );
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await sends("preview-first", "preview-both", "copy-both", "copy-undo");
  });

  it("All storeys above picks every storey above the source in one dry run", async () => {
    await openPlan("load");
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "All storeys above" }));
    await sends("preview-both");
    expect(within(dialog).getByRole("checkbox", { name: "First" })).toBeChecked();
    expect(within(dialog).getByRole("checkbox", { name: "Second" })).toBeChecked();
  });

  it("everything already there: the summary says so and Copy stays disabled", async () => {
    await openPlan("copy-both");
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "First" }));
    await sends("preview-again");
    await waitFor(() =>
      expect(preview(dialog)).toHaveTextContent("0 copied, 9 skipped: already there"),
    );
    expect(within(dialog).getByRole("button", { name: "Copy" })).toBeDisabled();
  });

  it("Cancel sends nothing but the dry runs", async () => {
    await openPlan("load");
    const dialog = await openDialog();
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "First" }));
    await sends("preview-first");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Copy storey" })).toBeNull());
    expect(sent()).toEqual(asRecorded("preview-first"));
  });
});
