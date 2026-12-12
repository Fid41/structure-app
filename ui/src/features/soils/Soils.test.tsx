// Soils page (spec 10 step 4b), against recorded engine responses (foundations-session.json).
// Adding sends every field (null for an empty depth); a cell edit sends ONLY its field
// (founder); the texts shown are the engine's.
import { openTab } from "../../test/tabs";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  FOUNDATION_STEPS,
  RECORDED_PATH,
  installFoundationsReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";

let engine: ReturnType<typeof installFoundationsReplay>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetQuickBeamStore();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

/** Open the recorded project as after step `from` and show the Soils page. */
async function openSoils(from: string) {
  engine = installFoundationsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
  const { path, project, code_label, history } = stateAfter(from, FOUNDATION_STEPS);
  act(() =>
    useProjectStore.setState({ opened: { path, project, code_label, history, notice: null } }),
  );
  openTab("Soils");
  return screen.getByRole("region", { name: "Soils" });
}

const sent = () => engine.edits().map((c) => [c.method, c.path, c.body]);
const asRecorded = (...names: string[]) =>
  names.map((n) => {
    const step = recorded(n, FOUNDATION_STEPS);
    return [step.method, step.route, step.body];
  });

async function sends(...names: string[]): Promise<void> {
  await waitFor(() => expect(sent()).toEqual(asRecorded(...names)));
}

function type(field: HTMLElement, text: string): void {
  fireEvent.change(field, { target: { value: text } });
  fireEvent.blur(field);
}

describe("soils page", () => {
  it("lists the soils with the engine's depth and level texts in the project unit", async () => {
    const page = await openSoils("soil-add");
    expect(
      within(page).getByRole("columnheader", { name: "Founding depth (mm)" }),
    ).toBeInTheDocument();
    expect(within(page).getByLabelText("Name of SP1")).toHaveValue("Laterite");
    expect(within(page).getByLabelText("Founding depth of SP1")).toHaveValue("1200");
    expect(within(page).getByLabelText("Founding depth level of SP1")).toHaveTextContent("−1.200");
    expect(within(page).getByLabelText("Groundwater depth of SP1")).toHaveValue("");
    expect(within(page).queryByLabelText("Groundwater depth level of SP1")).toBeNull();
    expect(within(page).getByLabelText("Used by (SP1)")).toHaveTextContent("–");
  });

  it("the table scrolls in its own positioned box, so the window never scrolls sideways", async () => {
    // jsdom cannot measure: the real app showed the window scrolling when the box was not
    // positioned (its visually hidden labels escaped it) and columns squeezed without widths.
    const page = await openSoils("soil-add");
    const table = within(page).getByRole("table", { name: "Soil profiles" });
    expect(table).toHaveClass("table-fixed");
    expect(table.parentElement).toHaveClass("relative", "min-w-0", "overflow-x-auto");
    expect(page).toHaveClass("min-w-0");
  });

  it("the add row sends every field, null for an empty depth", async () => {
    const page = await openSoils("pad-c1-undo");
    const add = within(page).getByRole("button", { name: "Add soil profile" });
    expect(add).toBeDisabled();
    fireEvent.change(within(page).getByLabelText("Name"), { target: { value: "Dense sand" } });
    fireEvent.change(within(page).getByLabelText("Allowable bearing"), {
      target: { value: "200" },
    });
    fireEvent.change(within(page).getByLabelText("Unit weight"), { target: { value: "18" } });
    fireEvent.click(add);
    await sends("soil-add-sand");
    await waitFor(() =>
      expect(within(page).getByLabelText("Name of SP2")).toHaveValue("Dense sand"),
    );
    expect(within(page).getByLabelText("Name")).toHaveValue(""); // the row is cleared
  });

  it("a cell edit sends only its field; editing the name keeps groundwater (founder)", async () => {
    const page = await openSoils("soil-add-sand");
    type(within(page).getByLabelText("Groundwater depth of SP1"), "800");
    await sends("soil-edit");
    await waitFor(() =>
      expect(within(page).getByLabelText("Groundwater depth level of SP1")).toHaveTextContent(
        "−0.800",
      ),
    );
    type(within(page).getByLabelText("Name of SP1"), "Red laterite");
    await sends("soil-edit", "soil-edit-name");
    await waitFor(() =>
      expect(within(page).getByLabelText("Name of SP1")).toHaveValue("Red laterite"),
    );
    expect(within(page).getByLabelText("Groundwater depth of SP1")).toHaveValue("800");
    // Clearing a depth sends null.
    type(within(page).getByLabelText("Groundwater depth of SP1"), "");
    await sends("soil-edit", "soil-edit-name", "soil-clear-groundwater");
    await waitFor(() =>
      expect(within(page).getByLabelText("Groundwater depth of SP1")).toHaveValue(""),
    );
  });

  it("an unchanged, unreadable or cleared required cell sends nothing and shows the saved value", async () => {
    const page = await openSoils("soil-add-sand");
    const bearing = within(page).getByLabelText("Allowable bearing pressure of SP1");
    type(bearing, "150");
    type(bearing, "abc");
    expect(bearing).toHaveValue("150");
    type(bearing, "");
    expect(bearing).toHaveValue("150");
    type(within(page).getByLabelText("Name of SP1"), "");
    expect(sent()).toEqual([]);
  });

  it("a refused soil: the engine's message goes to the Errors panel and the row keeps its values", async () => {
    const page = await openSoils("soil-clear-groundwater");
    fireEvent.change(within(page).getByLabelText("Name"), { target: { value: "Clay" } });
    fireEvent.change(within(page).getByLabelText("Allowable bearing"), {
      target: { value: "100" },
    });
    fireEvent.change(within(page).getByLabelText("Unit weight"), { target: { value: "18" } });
    const founding = within(page).getByLabelText("Founding depth");
    fireEvent.change(founding, { target: { value: "1200.5" } });
    fireEvent.click(within(page).getByRole("button", { name: "Add soil profile" }));
    await sends("soil-bad");
    await waitFor(() =>
      expect(
        useErrorStore
          .getState()
          .errors.map((e) => e.message)
          .join(),
      ).toContain("1200.5 mm: use whole millimetres"),
    );
    expect(within(page).getByLabelText("Name")).toHaveValue("Clay");
    // Fixed: added, then deleted after the confirmation.
    fireEvent.change(founding, { target: { value: "" } });
    fireEvent.click(within(page).getByRole("button", { name: "Add soil profile" }));
    await sends("soil-bad", "soil-add-clay");
    fireEvent.click(await within(page).findByRole("button", { name: "Delete SP3" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete soil SP3 (Clay)?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await sends("soil-bad", "soil-add-clay", "soil-delete-clay");
    await waitFor(() => expect(within(page).queryByLabelText("Name of SP3")).toBeNull());
  });

  it("a soil that foundations use cannot be deleted; the reason names them", async () => {
    const page = await openSoils("strip-w1");
    expect(within(page).getByLabelText("Used by (SP1)")).toHaveTextContent("F1, F2");
    expect(
      within(page).getByRole("button", { name: "Delete SP1 (used by F1, F2)" }),
    ).toBeDisabled();
    expect(within(page).getByRole("button", { name: "Delete SP2 (used by F3)" })).toBeDisabled();
  });
});
