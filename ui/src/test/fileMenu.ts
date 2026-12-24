import { fireEvent, screen, within } from "@testing-library/react";
import { openRibbonTab } from "./tabs";

/** Choose a File command (spec 28: the File tab's ribbon; was the File menu, unit 3.5g-1):
 * "Close project", "Save As…", … Recent projects is a dropdown in the same ribbon. */
export async function chooseFileMenu(label: string | RegExp): Promise<void> {
  openRibbonTab("File");
  const file = screen.getByRole("toolbar", { name: "File tools" });
  fireEvent.click(await within(file).findByRole("button", { name: label }));
}
