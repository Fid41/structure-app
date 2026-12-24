import { fireEvent, screen, within } from "@testing-library/react";
import { PAGES } from "../features/shell/tabs";

/** Open a page by its Ctrl+1…9 shortcut ("Grids", "Storeys", "Elements", …; spec 28: pages
 * keep their shortcuts and select their owner ribbon tab), or click a ribbon tab ("Beams",
 * "Analysis", …) when the label is not a page. */
export function openTab(label: string): void {
  const index = PAGES.findIndex((page) => page.label === label);
  if (index >= 0) {
    fireEvent.keyDown(window, { key: String(index + 1), ctrlKey: true });
    return;
  }
  openRibbonTab(label);
}

/** Click a ribbon tab in the tab row ("File", "Home", "Beams", …). */
export function openRibbonTab(label: string): void {
  fireEvent.click(
    within(screen.getByRole("tablist", { name: "Ribbon tabs" })).getByRole("tab", { name: label }),
  );
}

/** A command button in a ribbon tab: opens the tab, then finds the button by name. */
export function ribbonCommand(tab: string, name: string | RegExp): HTMLElement {
  openRibbonTab(tab);
  return within(screen.getByRole("toolbar", { name: `${tab} tools` })).getByRole("button", {
    name,
  });
}

/** The model actions (spec 28: moved from the tab row into the ribbon): Validate and Analyse
 * in Analysis | Run, Design and Re-run out-of-date in Design | Run, the calc sheet PDF in
 * File | Exchange (Reports | Export too). Opens the tab and returns the button. */
export function modelAction(name: string): HTMLElement {
  const tab =
    name === "Calc sheet PDF"
      ? "File"
      : ["Design", "Re-run out-of-date"].includes(name)
        ? "Design"
        : "Analysis";
  return ribbonCommand(tab, name);
}
