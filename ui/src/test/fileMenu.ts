import { fireEvent, screen, within } from "@testing-library/react";

/** Open the File menu (unit 3.5g-1) and choose an item ("Close project", "Save As…"). */
export async function chooseFileMenu(label: string | RegExp): Promise<void> {
  fireEvent.keyDown(screen.getByRole("button", { name: "File" }), { key: "Enter" });
  const menu = await screen.findByRole("menu");
  fireEvent.click(within(menu).getByRole("menuitem", { name: label }));
}
