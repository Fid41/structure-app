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
      ["Ground", "3.5"],
      ["Level 1", "3"],
      ["Roof", "3"],
    ] as const) {
      setField("New storey name", name);
      setField("Height", height);
      click("Add storey on top");
      await waitFor(() => expect(screen.getByLabelText("New storey name")).toHaveValue(""));
    }
    expectSent("add-ground", "add-level-1", "add-roof");
    expect(storeyRows()).toEqual([
      ["Roof", "3.000", "+6.500"],
      ["Level 1", "3.000", "+3.500"],
      ["Ground", "3.500", "±0.000"],
    ]);
  });

  it("a height edit is sent once on blur and every storey above moves", async () => {
    await openScreen("add-roof");
    const input = screen.getByLabelText("Height of Ground");
    fireEvent.focus(input);
    for (const text of ["4", "4.", "4.0"]) fireEvent.change(input, { target: { value: text } });
    expect(edits()).toEqual([]); // nothing per keystroke
    fireEvent.blur(input);
    await settled(1);
    expectSent("ground-height");
    expect(storeyRows()).toEqual([
      ["Roof", "3.000", "+7.000"],
      ["Level 1", "3.000", "+4.000"],
      ["Ground", "4.000", "±0.000"],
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
    commitField("Height of Ground", "3.500");
    commitField("Height of Roof", "three");
    await act(() => Promise.resolve());
    expect(edits()).toEqual([]);
    expect(screen.getByLabelText("Height of Roof")).toHaveValue("3.000");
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

    setField("X bays (e.g. 5 × 6.0)", "5 × 6.0");
    click("Add X bays");
    await settled(2);
    expect(lineRows("X")).toEqual([
      ["A", "first", "0.000"],
      ["B", "6.000", "6.000"],
      ["C", "6.000", "12.000"],
      ["D", "6.000", "18.000"],
      ["E", "6.000", "24.000"],
      ["F", "6.000", "30.000"],
    ]);
    expect(screen.getByLabelText("New X line label")).toHaveValue("G");

    setField("Y bays (e.g. 5 × 6.0)", "3x4.5");
    fireEvent.keyDown(screen.getByLabelText("Y bays (e.g. 5 × 6.0)"), { key: "Enter" });
    await settled(3);

    setField("X bays (e.g. 5 × 6.0)", "5 x 6,0");
    click("Add X bays");
    await settled(4);
    expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual([
      '"5 x 6,0": use a decimal point, e.g. "5 × 6.0"',
    ]);
    expect(screen.getByLabelText("X bays (e.g. 5 × 6.0)")).toHaveValue("5 x 6,0");

    setField("New X line spacing", "3");
    click("Add X line");
    await settled(5);
    expect(useErrorStore.getState().errors).toEqual([]); // cleared by the next success

    // The suggested label stays editable.
    expect(screen.getByLabelText("New Y line label")).toHaveValue("5");
    setField("New Y line label", "Y5");
    setField("New Y line spacing", "4");
    fireEvent.keyDown(screen.getByLabelText("New Y line spacing"), { key: "Enter" });
    await settled(6);
    expectSent("add-grid", "x-bays", "y-bays", "bad-bays", "x-line", "y-line-label");
    expect(lineRows("Y")).toEqual([
      ["1", "first", "0.000"],
      ["2", "4.500", "4.500"],
      ["3", "4.500", "9.000"],
      ["4", "4.500", "13.500"],
      ["Y5", "4.000", "17.500"],
    ]);
  });

  it("a spacing edit moves the lines after it; move keeps bays; delete keeps lines put", async () => {
    await openScreen("y-line-label");
    commitField("Spacing to line C", "7.5");
    await settled(1);
    expect(lineRows("X").map((r) => r[2])).toEqual([
      "0.000",
      "6.000",
      "13.500",
      "19.500",
      "25.500",
      "31.500",
      "34.500",
    ]);
    click("Move line D up");
    await settled(2);
    click("Delete line B");
    await settled(3);
    expectSent("edit-spacing-c", "move-d-up", "delete-b");
    expect(lineRows("X")).toEqual([
      ["A", "first", "0.000"],
      ["D", "12.000", "12.000"],
      ["C", "7.500", "19.500"],
      ["E", "6.000", "25.500"],
      ["F", "6.000", "31.500"],
      ["G", "3.000", "34.500"],
    ]);
    expect(screen.getByRole("button", { name: "Move line A up" })).toBeDisabled();
  });

  it("a skewed grid shows its angle; origin edits are sent; delete needs confirmation", async () => {
    await openScreen("delete-b");
    click("Add skewed grid");
    await settled(1);
    click("G2 · skewed");
    expect(screen.getByLabelText("Angle")).toHaveValue("30.000");
    commitField("Origin x", "12");
    await settled(2);
    commitField("Origin y", "-0.3");
    await settled(3);
    expect(screen.getByLabelText("Origin y")).toHaveValue("-0.300");

    // Empty axis: "Add line" adds one line at the origin; the spacing field is disabled.
    const spacing = screen.getByLabelText("New X line spacing");
    expect(spacing).toBeDisabled();
    expect(spacing).toHaveAccessibleDescription("first line is at the grid origin");
    expect(screen.getByLabelText("New X line label")).toHaveValue("A");
    click("Add X line");
    await settled(4);
    expect(lineRows("X", "G2")).toEqual([["A", "first", "0.000"]]);
    expect(screen.getByLabelText("New X line spacing")).toBeEnabled();
    const xSection = screen.getByRole("region", { name: "X lines of grid G2" });
    expect(within(xSection).queryByText("first line is at the grid origin")).toBeNull();
    expect(screen.getByLabelText("New Y line spacing")).toBeDisabled(); // Y still empty
    setField("New X line spacing", "5");
    click("Add X line");
    await settled(5);
    expect(lineRows("X", "G2")).toEqual([
      ["A", "first", "0.000"],
      ["B", "5.000", "5.000"],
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
