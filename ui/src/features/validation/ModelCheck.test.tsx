// The model check (spec 12 step 2), against the recorded engine session
// (validation-session.json, engine/tests/api/test_ui_fixture_validation.py): the report runs
// when the project opens, the drawer lists it grouped by severity, a click shows the issue
// on its storey (selection + zoom to the engine's box), the plan marks the elements, the
// list follows the selection, Analyse is blocked while errors exist and the report goes out
// of date after a model edit until Validate runs again.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import {
  RECORDED_PATH,
  VALIDATION_STEPS,
  installValidationReplay,
  recorded,
} from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { useCanvasStore } from "../canvas/canvasStore";
import { FIT_MARGIN_px } from "../canvas/gridShapes";
import { fitTo } from "../canvas/transform";
import { useEditorStore } from "../editor/editorStore";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { useValidationStore, type ValidationReport } from "./validationStore";

const SIZE = { width: 1000, height: 600 };
const BROKEN = recorded("validate-broken", VALIDATION_STEPS).response as ValidationReport;
const FIXED = recorded("validate-fixed", VALIDATION_STEPS).response as ValidationReport;
// Distinct token values so red, amber and the selection accent can be told apart.
const TOKENS = {
  "--token-status-fail": "rgb(210, 60, 60)",
  "--token-status-warn": "rgb(217, 154, 30)",
  "--token-brand-primary": "rgb(11, 115, 115)",
  "--token-status-fail-text": "rgb(188, 56, 42)",
  "--token-status-warn-text": "rgb(132, 99, 21)",
};

const descriptors = {
  width: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  height: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
};
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => SIZE.width,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => SIZE.height,
  });
});
afterAll(() => {
  if (descriptors.width)
    Object.defineProperty(HTMLElement.prototype, "clientWidth", descriptors.width);
  if (descriptors.height)
    Object.defineProperty(HTMLElement.prototype, "clientHeight", descriptors.height);
});

let engine: ReturnType<typeof installValidationReplay>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  useCanvasStore.getState().reset();
  useValidationStore.getState().clear();
  for (const [name, value] of Object.entries(TOKENS))
    document.documentElement.style.setProperty(name, value);
  installFakeProjectEngine().addFile(RECORDED_PATH);
});

afterEach(() => {
  uninstallFakeProjectEngine();
  for (const name of Object.keys(TOKENS)) document.documentElement.style.removeProperty(name);
});

/** The recorded project after C2 (two errors, one warning); the check runs on open. */
async function openBroken() {
  engine = installValidationReplay("c2");
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  const view = render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useValidationStore.getState().report).toEqual(BROKEN));
  return view;
}

const statusBar = () => screen.getByRole("contentinfo");
const drawer = () => screen.getByRole("region", { name: "Problems" });
const validateCalls = () => engine.calls.filter((c) => c.path === "/api/v1/validate");
const row = (text: string) => {
  const found = within(drawer())
    .getAllByRole("button")
    .find((b) => b.textContent.includes(text));
  if (found === undefined) throw new Error(`no issue row with ${text}`);
  return found;
};
const marks = (container: HTMLElement, name: string, id: string) => [
  ...container.querySelectorAll(`[data-name="${name}"][data-id="${id}"]`),
];

describe("the model check list", () => {
  it("runs on open and lists errors then warnings with glyph, word, fix and storey", async () => {
    await openBroken();
    expect(validateCalls()).toHaveLength(1);
    expect(statusBar()).toHaveTextContent("✗ Errors 2");
    expect(statusBar()).toHaveTextContent("⚠ Warnings 1");
    fireEvent.click(within(statusBar()).getByRole("button", { name: /^Model check/ }));
    expect(within(drawer()).getByRole("tab", { name: "Model check (3)" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const errors = within(drawer()).getByRole("region", { name: "Errors (2)" });
    const warnings = within(drawer()).getByRole("region", { name: "Warnings (1)" });
    const [b1, c2] = BROKEN.issues;
    if (!b1 || !c2) throw new Error("fixture");
    expect(errors).toHaveTextContent(b1.message);
    expect(errors).toHaveTextContent(b1.fix);
    expect(errors).toHaveTextContent("B1 · Ground");
    expect(errors).toHaveTextContent("C2 · First");
    expect(within(errors).getAllByText("Error:", { exact: false })).toHaveLength(2);
    expect(errors).toHaveTextContent("✗");
    expect(warnings).toHaveTextContent("⚠");
    expect(warnings).toHaveTextContent(
      "C1 has no foundation: base designed as pinned (condition 3)",
    );
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("a click shows the issue: its storey, the selection and a zoom to the engine's box", async () => {
    await openBroken();
    act(() => useLayoutStore.getState().openDrawer("check"));
    act(() => useLayoutStore.getState().setMainView("storeys"));
    fireEvent.click(row("C2 starts on First"));
    const c2 = BROKEN.issues[1];
    if (!c2?.extent) throw new Error("fixture");
    expect(useLayoutStore.getState().mainView).toBe("canvas");
    expect(useEditorStore.getState().currentStoreyId).toBe("S2");
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:C2"]);
    await waitFor(() =>
      expect(useCanvasStore.getState().transform).toEqual(fitTo(c2.extent, SIZE, FIT_MARGIN_px)),
    );
    fireEvent.click(row("B1: end at"));
    expect(useEditorStore.getState().currentStoreyId).toBe("S1");
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:B1"]);
  });

  it("follows the selection: rows naming a selected element are highlighted", async () => {
    await openBroken();
    act(() => useLayoutStore.getState().openDrawer("check"));
    act(() => useSelectionStore.getState().select(["element:C1"]));
    expect(row("C1 has no foundation")).toHaveAttribute("aria-pressed", "true");
    expect(row("C1 has no foundation")).toHaveClass("bg-selection");
    expect(row("B1: end at")).toHaveAttribute("aria-pressed", "false");
  });
});

describe("the plan", () => {
  it("marks the current storey's elements: red or amber outline and a ✗ / ⚠ badge", async () => {
    const { container } = await openBroken();
    act(() => useEditorStore.getState().setCurrentStorey("S1"));
    const [beam] = marks(container, "beam", "B1");
    const [column] = marks(container, "column", "C1");
    expect(beam).toHaveAttribute("data-stroke", TOKENS["--token-status-fail"]);
    expect(beam).toHaveAttribute("data-strokewidth", "2");
    expect(column).toHaveAttribute("data-stroke", TOKENS["--token-status-warn"]);
    expect(marks(container, "issue-badge", "B1")[0]).toHaveTextContent("✗");
    expect(marks(container, "issue-badge", "C1")[0]).toHaveTextContent("⚠");
    // The badges are text: the -text colours; the outlines keep the base status colours.
    expect(marks(container, "issue-badge", "B1")[0]).toHaveAttribute(
      "data-fill",
      TOKENS["--token-status-fail-text"],
    );
    expect(marks(container, "issue-badge", "C1")[0]).toHaveAttribute(
      "data-fill",
      TOKENS["--token-status-warn-text"],
    );
    // C2's issue is on First: nothing marked on Ground for it
    expect(marks(container, "issue-badge", "C2")).toHaveLength(0);
    act(() => useEditorStore.getState().setCurrentStorey("S2"));
    expect(marks(container, "issue-badge", "C2")[0]).toHaveTextContent("✗");
    expect(marks(container, "issue-badge", "B1")).toHaveLength(0);
  });

  it("a selected element keeps its selection outline; the badge stays", async () => {
    const { container } = await openBroken();
    act(() => useEditorStore.getState().setCurrentStorey("S1"));
    act(() => useSelectionStore.getState().select(["element:B1"]));
    const [beam] = marks(container, "beam", "B1");
    expect(beam).toHaveAttribute("data-stroke", TOKENS["--token-brand-primary"]);
    expect(marks(container, "issue-badge", "B1")[0]).toHaveTextContent("✗");
  });
});

describe("Analyse and out of date", () => {
  const analyse = () =>
    within(screen.getByRole("toolbar", { name: "Model actions" })).getByRole("button", {
      name: "Analyse",
    });

  it("Analyse is blocked with the error count; a model edit makes the report out of date", async () => {
    await openBroken();
    expect(analyse()).toBeDisabled();
    expect(analyse()).toHaveAccessibleDescription(
      "2 errors: fix them before analysing (see Model check)",
    );
    // C3 on B/1 holds B1's end: the model moves on, the report is out of date
    const c3 = recorded("c3", VALIDATION_STEPS).body as Parameters<
      ReturnType<typeof useGridsStoreysStore.getState>["command"]
    >[0];
    await act(() => useGridsStoreysStore.getState().command(c3));
    expect(validateCalls()).toHaveLength(1); // not re-run by itself (0.4 s for 15 storeys)
    expect(statusBar()).toHaveTextContent("⟳ out of date");
    expect(analyse()).toHaveAccessibleDescription(
      "The model changed since the last check: validate again",
    );
    fireEvent.click(
      within(screen.getByRole("toolbar", { name: "Model actions" })).getByRole("button", {
        name: "Validate",
      }),
    );
    await waitFor(() => expect(useValidationStore.getState().report).toEqual(FIXED));
    expect(statusBar()).not.toHaveTextContent("⟳ out of date"); // the model check marker
    expect(statusBar()).toHaveTextContent("✗ Errors 1");
    expect(statusBar()).toHaveTextContent("⚠ Warnings 2");
    expect(useLayoutStore.getState().drawerTab).toBe("check");
    expect(analyse()).toHaveAccessibleDescription(
      "1 error: fix them before analysing (see Model check)",
    );
  });
});
