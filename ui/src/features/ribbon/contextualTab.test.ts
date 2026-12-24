// The contextual tab (spec 28): a member the user selects shows its tab, only from Home or a
// member tab, never while a text field has focus.
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { useSelectionStore } from "../selection/selectionStore";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import type { RibbonTabId } from "../shell/tabs";
import { applyPick } from "../view3d/pick";
import { buildPrisms } from "../view3d/sceneGeometry";
import { memberTabOf, showMemberTab } from "./contextualTab";

const SAMPLE = plan.sample as ModelView;
const tab = () => useLayoutStore.getState().ribbonTab;
const from = (start: RibbonTabId) => useLayoutStore.getState().setRibbonTab(start);

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  useGridsStoreysStore.setState({ view: SAMPLE });
  useSelectionStore.getState().clear();
  useEditorStore.getState().reset();
});

afterEach(() => {
  document.body.innerHTML = "";
});

describe("contextual tab", () => {
  it("names the member tab of each kind of element, and none for anything else", () => {
    expect(memberTabOf("C1")).toBe("columns");
    expect(memberTabOf("B2")).toBe("beams");
    expect(memberTabOf("S1")).toBe("slabs");
    expect(memberTabOf("W1")).toBe("walls");
    expect(memberTabOf("F3")).toBe("foundations");
    expect(memberTabOf("SP1")).toBeNull();
    useGridsStoreysStore.setState({ view: null });
    expect(memberTabOf("C1")).toBeNull();
  });

  it("switches from Home and from a member tab, never from the other tabs", () => {
    from("home");
    showMemberTab("B1");
    expect(tab()).toBe("beams");
    showMemberTab("F1");
    expect(tab()).toBe("foundations");
    for (const other of [
      "file",
      "gridsStoreys",
      "loads",
      "analysis",
      "design",
      "detailing",
      "reports",
    ] as const) {
      from(other);
      showMemberTab("C1");
      expect(tab(), other).toBe(other);
    }
  });

  it("does nothing while a text field has focus", () => {
    from("home");
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();
    showMemberTab("S1");
    expect(tab()).toBe("home");
    field.blur();
    showMemberTab("S1");
    expect(tab()).toBe("slabs");
  });

  it("a 3D pick shows the member's tab", () => {
    from("home");
    const wall = buildPrisms(SAMPLE).find((p) => p.id === "W1");
    if (!wall) throw new Error("no W1 prism");
    applyPick(SAMPLE, { prism: wall, z_mm: 1000 }, false);
    expect(useSelectionStore.getState().selectedIds).toEqual(["element:W1"]);
    expect(tab()).toBe("walls");
  });
});
