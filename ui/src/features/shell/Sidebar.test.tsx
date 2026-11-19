import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { resetProjectStore } from "../project/projectStore";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "./layoutStore";
import { Sidebar } from "./Sidebar";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
  resetProjectStore();
});

function sidebar(): HTMLElement {
  return screen.getByRole("navigation", { name: "Sidebar" });
}

describe("Sidebar (model explorer only, unit 3.5f)", () => {
  it("holds no page navigation; without a project it says so", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    expect(sidebar()).toHaveTextContent("No project open");
    for (const label of ["Project", "Grids & Storeys", "Loads", "Soils", "Quick Design: Beam"]) {
      expect(screen.queryByRole("button", { name: label })).not.toBeInTheDocument();
    }
  });

  it("collapses to a thin rail with an expand button", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar (Ctrl+B)" }));
    expect(sidebar()).toHaveAttribute("data-collapsed", "true");
    expect(screen.queryByTestId("model-tree-box")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Expand sidebar (Ctrl+B)" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("remembers the collapsed state after a restart", async () => {
    const { unmount } = render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar (Ctrl+B)" }));
    const saved = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    unmount();

    // Restart: fresh in-memory state, then hydrate from what was saved.
    useLayoutStore.setState(LAYOUT_DEFAULTS);
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, saved ?? "");
    await useLayoutStore.persist.rehydrate();
    render(<Sidebar />, { wrapper: AppProviders });

    expect(sidebar()).toHaveAttribute("data-collapsed", "true");
  });
});
