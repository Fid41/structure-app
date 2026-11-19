import { fireEvent, screen, within } from "@testing-library/react";

/** Click a page tab in the tab bar ("Grids", "Storeys", "Project", …). */
export function openTab(label: string): void {
  fireEvent.click(
    within(screen.getByRole("tablist", { name: "Pages" })).getByRole("tab", { name: label }),
  );
}
