// Ribbon v2 (spec 28): no command may be lost. BEFORE lists every command the pre-v2 app
// offered in its ribbon, File menu and tab row (taken from the running app before the
// regrouping, as "page | group | label"), each with where it is now. The tool options and
// the underlay group, which appear only with their tool or underlay, are checked in
// Ribbon.test.tsx and UnderlayPlan.test.tsx. The two greyed placeholders of unbuilt specs
// ("Results table", "Report builder") are hidden by the spec's rule and checked as absent.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { RECORDED_PATH, installPlacementReplay } from "../../test/fakeGridsEngine";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { openRibbonTab } from "../../test/tabs";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { useSelectionStore } from "../selection/selectionStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { RIBBON_TABS } from "../shell/tabs";

/** [before, now]: "row" = the tab row; otherwise "tab | group | label". */
const BEFORE: [string, string][] = [
  ["Project | Project | Setup", "File | Setup | Project settings"],
  ["Project | Project | Settings…", "File | Setup | Settings…"],
  ["Project | Quick Design | Beam", "Home | Start from | Quick Design: Beam"],
  ["Grids | Grid | Orthogonal grid", "Grid & Storeys | Grid | Orthogonal grid"],
  ["Grids | Grid | Skewed grid", "Grid & Storeys | Grid | Skewed grid"],
  ["Grids | Lines | Add line", "Grid & Storeys | Grid | Add line"],
  ["Grids | Lines | Bays", "Grid & Storeys | Grid | Bays"],
  ["Grids | View | Hide grid", "Grid & Storeys | Grid | Hide grid"],
  ["Grids | View | Zoom to fit", "Home | View | Zoom to fit"],
  ["Storeys | Storeys | Add storey", "Grid & Storeys | Storeys | Add storey"],
  ["Storeys | Storeys | Base level", "Grid & Storeys | Storeys | Base level"],
  ["Storeys | Copy | Copy storey…", "Grid & Storeys | Storeys | Copy storey…"],
  ["Elements | Select | Select", "Columns | Create | Select"],
  ["Elements | Structure | Column", "Columns | Create | Column"],
  ["Elements | Structure | Beam", "Beams | Create | Beam"],
  ["Elements | Structure | Wall", "Walls | Create | Wall"],
  ["Elements | Structure | Slab", "Slabs | Create | Slab"],
  ["Elements | Structure | Cantilever slab", "Slabs | Create | Cantilever slab"],
  ["Elements | Foundations | Foundation", "Foundations | Create | Foundation"],
  ["Elements | Modify | Rotate 90°", "Columns | Edit | Rotate 90°"],
  ["Elements | Modify | Delete", "Columns | Edit | Delete"],
  ["Elements | Draw | Chain beams", "Beams | Create | Chain beams"],
  ["Elements | Draw | Show sizes", "Home | View | Show sizes"],
  ["Elements | Storey | Copy storey…", "Columns | Edit | Copy storey…"],
  ["Elements | Storey | Underlay…", "Home | Import | Underlay…"],
  ["Elements | View | 2D", "Home | View | 2D"],
  ["Elements | View | 3D", "Home | View | 3D"],
  ["Elements | View | Split", "Home | View | Split"],
  ["Elements | View | Zoom to fit", "Home | View | Zoom to fit"],
  ["Loads | Loads | Load types…", "Loads | Cases | Load types…"],
  ["Loads | Loads | Area load…", "Loads | Assign | Area load…"],
  ["Loads | Loads | Line load…", "Loads | Assign | Line load…"],
  ["Loads | Loads | Point load…", "Loads | Assign | Point load…"],
  ["Loads | Show loads | All", "Loads | Show loads | All"],
  ["Loads | Show loads | Dead", "Loads | Show loads | Dead"],
  ["Loads | Show loads | SDL", "Loads | Show loads | SDL"],
  ["Loads | Show loads | Imposed", "Loads | Show loads | Imposed"],
  ["Loads | Show loads | Roof imposed", "Loads | Show loads | Roof imposed"],
  ["Loads | Library | Library…", "Loads | Cases | Library…"],
  ["Loads | Library | Combinations", "Loads | Check | Combinations"],
  ["Soils | Soil profiles | Add soil profile", "Foundations | Soil | Add soil profile"],
  ["Results | Run | Validate", "Analysis | Run | Validate"],
  ["Results | Run | Analyse", "Analysis | Run | Analyse"],
  ["Results | Run | Design", "Design | Run | Design"],
  ["Results | Run | Re-run out-of-date", "Design | Run | Re-run out-of-date"],
  ["Results | Run | PDF", "Reports | Export | Calc sheet PDF"],
  ["Drawings | Drawings | Member drawings", "Detailing | Details | Member drawings"],
  ["Drawings | Schedules | Bar bending schedule", "Detailing | Bars | Bar bending schedule"],
  ["Reports | Reports | Bar bending schedule", "Reports | Report | Bar bending schedule"],
  ["Reports | Reports | Calc sheet PDF", "Reports | Export | Calc sheet PDF"],
  ["row | File", "tab | File"],
  ["row | Quick Design: Beam", "Home | Start from | Quick Design: Beam"],
  ["row | Validate", "Analysis | Run | Validate"],
  ["row | Analyse", "Analysis | Run | Analyse"],
  ["row | Re-run out-of-date", "Design | Run | Re-run out-of-date"],
  ["row | Design", "Design | Run | Design"],
  ["row | PDF", "Reports | Export | Calc sheet PDF"],
  ["file | New project…", "File | Project | New project…"],
  ["file | Open…", "File | Project | Open…"],
  ["file | Recent projects", "File | Project | Recent projects"],
  ["file | Save", "File | Project | Save"],
  ["file | Save As…", "File | Project | Save As…"],
  ["file | Recover…", "File | Project | Recover…"],
  ["file | Close project", "File | Project | Close project"],
  ["file | Settings…", "File | Setup | Settings…"],
  ["file | Exit", "File | Exit | Exit"],
];

/** Unbuilt tools (spec 28 §3 and the Figma 21d tools v1 has not built): never shown. */
const HIDDEN = [
  "Results table",
  "Report builder",
  "Import DWG / DXF",
  "DWG underlay",
  "Layer mapping",
  "Re-import",
  "Pile cap",
  "Raft",
  "Retaining wall",
  "Staircase",
  "Learn mode",
  "AI guide",
  "AI tutor",
  "Export Word",
  "Export Excel",
  "Export DXF",
  "Word",
  "Excel",
  "Worked examples",
  "Templates",
  "Template",
  "Single element",
  "N–M chart",
  "End releases",
  "Opening",
  "Wind",
  "Drawing sheets",
  "Quantities",
  "Export all (ZIP)",
];

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  useEditorStore.getState().reset();
  useSelectionStore.getState().clear();
  installFakeProjectEngine().addFile(RECORDED_PATH);
  window.appWindow = {
    platform: "win32",
    setOverlay: () => Promise.resolve(true),
    quit: () => Promise.resolve(),
  };
});

afterEach(() => {
  delete window.appWindow;
  uninstallFakeProjectEngine();
});

async function openApp() {
  installPlacementReplay("load");
  await act(() => useProjectStore.getState().openProject(RECORDED_PATH));
  render(<AppShell />, { wrapper: AppProviders });
  await waitFor(() => expect(useGridsStoreysStore.getState().view).not.toBeNull());
}

const nameOf = (b: Element) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim();

/** Every button name in a tab's ribbon, by group. */
function ribbonButtons(tab: string): Map<string, string[]> {
  openRibbonTab(tab);
  const ribbon = screen.getByRole("toolbar", { name: `${tab} tools` });
  return new Map(
    within(ribbon)
      .getAllByRole("group")
      .map((g) => [
        g.getAttribute("aria-label") ?? "",
        within(g).queryAllByRole("button").map(nameOf),
      ]),
  );
}

describe("command inventory (spec 28)", () => {
  it("every pre-v2 command is reachable in v2 where the regrouping put it", async () => {
    await openApp();
    const row = screen.getByTestId("tab-bar");
    const rowButtons = within(row).queryAllByRole("button").map(nameOf);
    const tabs = within(screen.getByRole("tablist", { name: "Ribbon tabs" }))
      .getAllByRole("tab")
      .map(nameOf);
    const ribbons = new Map(RIBBON_TABS.map((t) => [t.label, ribbonButtons(t.label)]));
    const missing: string[] = [];
    for (const [before, now] of BEFORE) {
      const parts = now.split(" | ");
      let found: boolean;
      if (parts[0] === "row") found = rowButtons.includes(parts[1] ?? "");
      else if (parts[0] === "tab") found = tabs.includes(parts[1] ?? "");
      else {
        const [tab = "", group = "", label = ""] = parts;
        found = ribbons.get(tab)?.get(group)?.includes(label) ?? false;
      }
      if (!found) missing.push(`${before} → ${now}`);
    }
    expect(missing).toEqual([]);
    expect(BEFORE).toHaveLength(66);
    // Spec 28 (founder): the tab row holds the tabs only; the moved commands are also here.
    expect(rowButtons).toEqual([]);
    expect(ribbons.get("File")?.get("Exchange")).toContain("Calc sheet PDF");
    expect(ribbons.get("Analysis")?.get("Run")).toContain("Re-run out-of-date");
  });

  it("hidden tools: no unbuilt tool appears in any tab, group or the tab row", async () => {
    await openApp();
    const shown = new Set<string>();
    for (const tab of RIBBON_TABS) {
      for (const [group, names] of ribbonButtons(tab.label)) {
        shown.add(group);
        for (const name of names) shown.add(name);
      }
    }
    for (const b of within(screen.getByTestId("tab-bar")).queryAllByRole("button"))
      shown.add(nameOf(b));
    expect(HIDDEN.filter((name) => shown.has(name))).toEqual([]);
    // and nothing is greyed "Coming in spec …" any more
    expect(document.body.textContent).not.toMatch(/Coming in spec/);
  });
});
