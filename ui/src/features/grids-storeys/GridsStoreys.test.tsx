// Grids & Storeys screen and storey picker (spec 09 step 2b), against recorded engine
// responses (test/fakeGridsEngine.ts). Every number checked is the engine's text.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  RECORDED_PATH,
  installGridsReplay,
  recorded,
  stateAfter,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useGridsStoreysStore } from "./gridsStoreysStore";

const MINUS = "−";
let project: ReturnType<typeof installFakeProjectEngine>;
let grids: ReturnType<typeof installGridsReplay>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetQuickBeamStore();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  project = installFakeProjectEngine();
  project.addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

/** Open the recorded project with its grids and storeys as after step `from`. */
async function openScreen(from = "load"): Promise<void> {
  grids = installGridsReplay(from);
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Sidebar" })).getByRole("button", {
      name: "Grids & Storeys",
    }),
  );
  await screen.findByRole("heading", { name: "Grids & Storeys" });
}

function edits(): unknown[] {
  return grids.edits().map((c) => c.body);
}

function expectSent(...names: string[]): void {
  expect(grids.edits().map((c) => [c.method, c.path, c.body])).toEqual(
    names.map((n) => {
      const step = recorded(n);
      return [step.method, step.route, step.body];
    }),
  );
}

function storeyRows(): string[][] {
  const table = screen.getByRole("table", { name: "Storeys, top first" });
  return within(table)
    .getAllByRole("row")
    .slice(1)
    .map((row) => {
      const [name, height] = within(row).getAllByRole("textbox") as HTMLInputElement[];
      const level = within(row).getByLabelText(/^Level of/).textContent ?? "";
      return [name?.value ?? "", height?.value ?? "", level];
    });
}

function setField(label: string, value: string): void {
  const input = screen.getByLabelText(label);
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value } });
}

function commitField(label: string, value: string): void {
  setField(label, value);
  fireEvent.blur(screen.getByLabelText(label));
}

function click(name: string | RegExp): void {
  fireEvent.click(screen.getByRole("button", { name }));
}

async function settled(count: number): Promise<void> {
  await waitFor(() => expect(grids.edits()).toHaveLength(count));
  await act(() => Promise.resolve());
}

function lineRows(axis: "X" | "Y", grid = "G1"): string[][] {
  const section = screen.getByRole("region", { name: `${axis} lines of grid ${grid}` });
  return within(section)
    .getAllByRole("row")
    .slice(1)
    .map((row) => {
      const inputs = within(row).getAllByRole("textbox") as HTMLInputElement[];
      const offset = within(row).getByLabelText(/^Offset of line/).textContent ?? "";
      return [inputs[0]?.value ?? "", inputs[1]?.value ?? "first", offset];
    });
}

describe("storeys", () => {
  it("adds storeys on top; the table runs top-down with the engine's levels", async () => {
    await openScreen();
    expect(screen.getByText("No storeys yet.")).toBeInTheDocument();
    for (const [name, height] of [
      ["Ground", "3500"],
      ["Level 1", "3000"],
      ["Roof", "3000"],
    ] as const) {
      setField("New storey name", name);
      setField("Height", height);
      click("Add storey on top");
      await waitFor(() => expect(screen.getByLabelText("New storey name")).toHaveValue(""));
    }
    expectSent("add-ground", "add-level-1", "add-roof");
    expect(storeyRows()).toEqual([
      ["Roof", "3000", "+6.500"],
      ["Level 1", "3000", "+3.500"],
      ["Ground", "3500", "±0.000"],
    ]);
  });

  it("a height edit is sent once on blur and every storey above moves", async () => {
    await openScreen("add-roof");
    const input = screen.getByLabelText("Height of Ground");
    fireEvent.focus(input);
    for (const text of ["4", "40", "400", "4000"])
      fireEvent.change(input, { target: { value: text } });
    expect(edits()).toEqual([]); // nothing per keystroke
    fireEvent.blur(input);
    await settled(1);
    expectSent("ground-height");
    expect(storeyRows()).toEqual([
      ["Roof", "3000", "+7.000"],
      ["Level 1", "3000", "+4.000"],
      ["Ground", "4000", "±0.000"],
    ]);
  });

  it("a refused rename goes to the Errors panel and the saved name shows again", async () => {
    await openScreen("rename-roof");
    commitField("Name of Roof level", "Ground");
    await settled(1);
    expectSent("duplicate-name");
    expect(useErrorStore.getState().errors.map((e) => [e.source, e.message])).toEqual([
      ["Grids & storeys", "duplicate storey name: Ground"],
    ]);
    await waitFor(() =>
      expect(screen.getByLabelText("Name of Roof level")).toHaveValue("Roof level"),
    );
  });

  it("move up follows the displayed order (higher in the building)", async () => {
    await openScreen("rename-roof");
    expect(screen.getByRole("button", { name: "Move Roof level up" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Move Ground down" })).toBeDisabled();
    click("Move Level 1 up");
    await settled(1);
    expectSent("move-level-1-up");
    expect(storeyRows().map((r) => [r[0], r[2]])).toEqual([
      ["Level 1", "+7.000"],
      ["Roof level", "+4.000"],
      ["Ground", "±0.000"],
    ]);
  });

  it("the base level is edited at the top and every level restacks", async () => {
    await openScreen("move-level-1-up");
    expect(screen.getByLabelText("Base level (lowest storey)")).toHaveValue("±0.000");
    commitField("Base level (lowest storey)", "-1.2");
    await settled(1);
    expectSent("base-level");
    expect(screen.getByLabelText("Base level (lowest storey)")).toHaveValue(`${MINUS}1.200`);
    expect(storeyRows().map((r) => r[2])).toEqual(["+5.800", "+2.800", `${MINUS}1.200`]);
  });

  it("an unchanged or unreadable entry sends nothing", async () => {
    await openScreen("add-roof");
    commitField("Height of Ground", "3500");
    commitField("Height of Roof", "three");
    await act(() => Promise.resolve());
    expect(edits()).toEqual([]);
    expect(screen.getByLabelText("Height of Roof")).toHaveValue("3000");
  });

  it("deleting a storey needs confirmation; Cancel sends nothing", async () => {
    await openScreen("base-level");
    click("Delete Level 1");
    const dialog = await screen.findByRole("dialog", { name: "Delete storey Level 1?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(edits()).toEqual([]);
    click("Delete Level 1");
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }),
    );
    await settled(1);
    expectSent("delete-level-1");
    expect(storeyRows().map((r) => r[0])).toEqual(["Roof level", "Ground"]);
  });
});

describe("storey picker", () => {
  it("lists storeys top-down, starts at the lowest and switches storey", async () => {
    await openScreen("rename-roof");
    const picker = screen.getByLabelText("Storey");
    expect(
      within(picker)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Roof level (+7.000)", "Level 1 (+4.000)", "Ground (±0.000)"]);
    expect(picker).toHaveValue("S1");
    fireEvent.change(picker, { target: { value: "S3" } });
    expect(useEditorStore.getState().currentStoreyId).toBe("S3");
    expect(picker).toHaveValue("S3");
  });

  it("falls back to the lowest storey when the shown one is deleted", async () => {
    await openScreen("base-level");
    fireEvent.change(screen.getByLabelText("Storey"), { target: { value: "S2" } });
    click("Delete Level 1");
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }),
    );
    await settled(1);
    expect(screen.getByLabelText("Storey")).toHaveValue("S1");
  });

  it("is disabled without storeys", async () => {
    await openScreen();
    expect(screen.getByLabelText("Storey")).toBeDisabled();
  });
});

describe("grids", () => {
  it("adds a grid, quick bays and single lines with the engine's labels", async () => {
    await openScreen("delete-level-1");
    expect(screen.getByText("No grids yet.")).toBeInTheDocument();
    click("Add orthogonal grid");
    await settled(1);
    expect(screen.getByLabelText("New X line label")).toHaveValue("A");

    setField("X bays (e.g. 5 × 6000)", "5 × 6000");
    click("Add X bays");
    await settled(2);
    expect(lineRows("X")).toEqual([
      ["A", "first", "0"],
      ["B", "6000", "6000"],
      ["C", "6000", "12000"],
      ["D", "6000", "18000"],
      ["E", "6000", "24000"],
      ["F", "6000", "30000"],
    ]);
    expect(screen.getByLabelText("New X line label")).toHaveValue("G");

    setField("Y bays (e.g. 5 × 6000)", "3x4500");
    fireEvent.keyDown(screen.getByLabelText("Y bays (e.g. 5 × 6000)"), { key: "Enter" });
    await settled(3);

    setField("X bays (e.g. 5 × 6000)", "5 x 6,000");
    click("Add X bays");
    await settled(4);
    expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
      '"5 x 6,000": no commas (use a decimal point, no thousands separator), e.g. "5 × 6000"',
    ]);
    expect(screen.getByLabelText("X bays (e.g. 5 × 6000)")).toHaveValue("5 x 6,000");

    setField("New X line spacing", "3000");
    click("Add X line");
    await settled(5);
    expect(useErrorStore.getState().errors).toEqual([]); // cleared by the next success

    // The suggested label stays editable.
    expect(screen.getByLabelText("New Y line label")).toHaveValue("5");
    setField("New Y line label", "Y5");
    setField("New Y line spacing", "4000");
    fireEvent.keyDown(screen.getByLabelText("New Y line spacing"), { key: "Enter" });
    await settled(6);
    expectSent("add-grid", "x-bays", "y-bays", "bad-bays", "x-line", "y-line-label");
    expect(lineRows("Y")).toEqual([
      ["1", "first", "0"],
      ["2", "4500", "4500"],
      ["3", "4500", "9000"],
      ["4", "4500", "13500"],
      ["Y5", "4000", "17500"],
    ]);
  });

  it("a spacing edit moves the lines after it; move keeps bays; delete keeps lines put", async () => {
    await openScreen("y-line-label");
    commitField("Spacing to line C", "7500");
    await settled(1);
    expect(lineRows("X").map((r) => r[2])).toEqual([
      "0",
      "6000",
      "13500",
      "19500",
      "25500",
      "31500",
      "34500",
    ]);
    click("Move line D up");
    await settled(2);
    click("Delete line B");
    await settled(3);
    expectSent("edit-spacing-c", "move-d-up", "delete-b");
    expect(lineRows("X")).toEqual([
      ["A", "first", "0"],
      ["D", "12000", "12000"],
      ["C", "7500", "19500"],
      ["E", "6000", "25500"],
      ["F", "6000", "31500"],
      ["G", "3000", "34500"],
    ]);
    expect(screen.getByRole("button", { name: "Move line A up" })).toBeDisabled();
  });

  it("a skewed grid shows its angle; origin edits are sent; delete needs confirmation", async () => {
    await openScreen("delete-b");
    click("Add skewed grid");
    await settled(1);
    click("G2 · skewed");
    expect(screen.getByLabelText("Angle")).toHaveValue("30.000");
    commitField("Origin x", "12000");
    await settled(2);
    commitField("Origin y", "-300");
    await settled(3);
    expect(screen.getByLabelText("Origin y")).toHaveValue("-300");

    // Empty axis: "Add line" adds one line at the origin; the spacing field is disabled.
    const spacing = screen.getByLabelText("New X line spacing");
    expect(spacing).toBeDisabled();
    expect(spacing).toHaveAccessibleDescription("first line is at the grid origin");
    expect(screen.getByLabelText("New X line label")).toHaveValue("A");
    click("Add X line");
    await settled(4);
    expect(lineRows("X", "G2")).toEqual([["A", "first", "0"]]);
    expect(screen.getByLabelText("New X line spacing")).toBeEnabled();
    const xSection = screen.getByRole("region", { name: "X lines of grid G2" });
    expect(within(xSection).queryByText("first line is at the grid origin")).toBeNull();
    expect(screen.getByLabelText("New Y line spacing")).toBeDisabled(); // Y still empty
    setField("New X line spacing", "5000");
    click("Add X line");
    await settled(5);
    expect(lineRows("X", "G2")).toEqual([
      ["A", "first", "0"],
      ["B", "5000", "5000"],
    ]);
    click("Delete grid G2");
    fireEvent.click(
      within(await screen.findByRole("dialog", { name: "Delete grid G2?" })).getByRole("button", {
        name: "Delete",
      }),
    );
    await settled(6);
    expectSent(
      "add-skewed",
      "skewed-origin-x",
      "skewed-origin-y",
      "skewed-first-line",
      "skewed-second-line",
      "delete-skewed",
    );
    expect(screen.queryByRole("button", { name: "G2 · skewed" })).toBeNull();
    expect(screen.queryByLabelText("Angle")).toBeNull();
  });
});

it("grids and storeys show again after close and reopen", async () => {
  await openScreen("delete-b");
  const before = [storeyRows(), lineRows("X"), lineRows("Y")];
  await act(() => useProjectStore.getState().closeProject());
  expect(useGridsStoreysStore.getState().view).toBeNull();
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  useLayoutStore.getState().setMainView("gridsStoreys");
  await screen.findByRole("heading", { name: "Grids & Storeys" });
  await waitFor(() => expect([storeyRows(), lineRows("X"), lineRows("Y")]).toEqual(before));
  expect(stateAfter("delete-b").view.storeys).toHaveLength(2);
});

it("the project setup sends the skip I and O setting", async () => {
  await openScreen();
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Sidebar" })).getByRole("button", {
      name: "Project",
    }),
  );
  const box = await screen.findByLabelText("Skip I and O in suggested grid labels");
  expect(box).toBeChecked();
  fireEvent.click(box);
  await waitFor(() => expect(project.settingsBodies().at(-1)?.skip_io_labels).toBe(false));
});

it("field suffixes and table headers show the engine's length unit", async () => {
  await openScreen("add-grid");
  const xLines = screen.getByRole("region", { name: "X lines of grid G1" });
  expect(within(xLines).getByRole("columnheader", { name: "Spacing (mm)" })).toBeInTheDocument();
  expect(within(xLines).getByRole("columnheader", { name: "Offset (mm)" })).toBeInTheDocument();
  expect(screen.getByRole("columnheader", { name: "Height (mm)" }).className).toContain(
    "whitespace-nowrap",
  );
  expect(screen.getByRole("columnheader", { name: "Level (m)" })).toBeInTheDocument();
  const suffix = (label: string) =>
    within(screen.getByLabelText(label).parentElement as HTMLElement).getByTestId("unit-suffix")
      .textContent;
  expect(suffix("Origin x")).toBe("mm");
  expect(suffix("Height")).toBe("mm");
  expect(suffix("Height of Ground")).toBe("mm");
  // Empty axes say how to start.
  expect(
    within(xLines).getByText(
      "No X lines yet. Add the first line (at the grid origin) or bays below.",
    ),
  ).toBeInTheDocument();
  expect(screen.getByLabelText("X bays (e.g. 5 × 6000)")).toBeInTheDocument();
});

it("the project setup sends the length unit", async () => {
  await openScreen();
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Sidebar" })).getByRole("button", {
      name: "Project",
    }),
  );
  const select = await screen.findByLabelText("Length unit (grids, storey heights)");
  expect(select).toHaveValue("mm");
  fireEvent.change(select, { target: { value: "m" } });
  await waitFor(() => expect(project.settingsBodies().at(-1)?.length_unit).toBe("m"));
});

it("the model tree eye toggle hides and shows a grid through the engine (unit 3.5c)", async () => {
  await openScreen("skewed-second-line");
  const sidebar = screen.getByRole("navigation", { name: "Sidebar" });
  fireEvent.click(within(sidebar).getByRole("button", { name: "Elements" }));
  const tree = screen.getByRole("tree", { name: "Model tree" });
  const g2 = () => within(tree).getByRole("treeitem", { name: /^G2/ });
  fireEvent.click(within(g2()).getByRole("button", { name: "Hide grid G2" }));
  await waitFor(() => expect(g2()).toHaveTextContent("(hidden)"));
  fireEvent.click(within(g2()).getByRole("button", { name: "Show grid G2" }));
  await waitFor(() => expect(g2()).not.toHaveTextContent("(hidden)"));
  expectSent("hide-skewed", "show-skewed");
  expect(useErrorStore.getState().errors).toEqual([]);
});

it("closing the project clears the selection", async () => {
  await openScreen("skewed-second-line");
  const sidebar = screen.getByRole("navigation", { name: "Sidebar" });
  fireEvent.click(within(sidebar).getByRole("button", { name: "Elements" }));
  fireEvent.click(screen.getByRole("treeitem", { name: /^G1/ }));
  expect(useSelectionStore.getState().selectedIds).toEqual(["grid:G1"]);
  await act(() => useProjectStore.getState().closeProject());
  expect(useSelectionStore.getState().selectedIds).toEqual([]);
});

it("the explorer saves its expanded nodes through the engine (unit 3.5d)", async () => {
  await openScreen("skewed-second-line");
  const sidebar = screen.getByRole("navigation", { name: "Sidebar" });
  fireEvent.click(within(sidebar).getByRole("button", { name: "Elements" }));
  const tree = screen.getByRole("tree", { name: "Model tree" });
  const rowKeys = () =>
    within(tree)
      .getAllByRole("treeitem")
      .map((r) => r.getAttribute("data-key"));
  fireEvent.click(screen.getByRole("button", { name: "Expand G1 · orthogonal" }));
  expect(rowKeys()).toContain("grid:G1/x"); // shown at once
  await waitFor(() =>
    expect(useGridsStoreysStore.getState().view?.tree_expanded).toEqual([
      "project",
      "grids",
      "storeys",
      "grid:G1",
    ]),
  );
  fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
  await waitFor(() =>
    expect(useGridsStoreysStore.getState().view?.tree_expanded).toEqual(["project"]),
  );
  expect(rowKeys()).toEqual(["project", "grids", "storeys", "foundations"]);
  expectSent("expand-g1", "collapse-all");
  expect(useErrorStore.getState().errors).toEqual([]);
});

it("a refused expand state goes back to the engine's and is reported (unit 3.5d)", async () => {
  await openScreen("skewed-second-line");
  const sidebar = screen.getByRole("navigation", { name: "Sidebar" });
  fireEvent.click(within(sidebar).getByRole("button", { name: "Elements" }));
  const g2 = () =>
    within(screen.getByRole("tree", { name: "Model tree" }))
      .getAllByRole("treeitem")
      .find((r) => r.getAttribute("data-key") === "grid:G2");
  // Not a recorded request: the replay answers with an error, as a refusing engine would.
  fireEvent.click(screen.getByRole("button", { name: "Expand G2 · skewed 30.000°" }));
  expect(g2()).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(g2()).toHaveAttribute("aria-expanded", "false"));
  expect(useErrorStore.getState().errors.map((e) => e.source)).toEqual(["Grids & storeys"]);
  expect(useGridsStoreysStore.getState().pendingExpanded).toBeNull();
});
