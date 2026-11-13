import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "./layoutStore";
import { SIDEBAR_SECTIONS, Sidebar } from "./Sidebar";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

function sidebar(): HTMLElement {
  return screen.getByRole("navigation", { name: "Sidebar" });
}

describe("Sidebar", () => {
  it("lists the eight sections with visible labels when expanded", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    expect(SIDEBAR_SECTIONS).toHaveLength(8);
    for (const { label } of SIDEBAR_SECTIONS) {
      expect(within(sidebar()).getByText(label)).toBeInTheDocument();
    }
  });

  it("collapses to icons only, keeping each section's accessible name", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar (Ctrl+B)" }));

    expect(sidebar()).toHaveAttribute("data-collapsed", "true");
    expect(within(sidebar()).queryByText("Loads")).not.toBeInTheDocument();
    expect(within(sidebar()).getByRole("button", { name: "Loads" })).toBeInTheDocument();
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

  it("has Quick Design → Beam, named by a tooltip label when collapsed", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    expect(within(sidebar()).getByText("Quick Design")).toBeInTheDocument();
    fireEvent.click(within(sidebar()).getByRole("button", { name: "Beam" }));
    expect(useLayoutStore.getState().mainView).toBe("quickBeam");

    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar (Ctrl+B)" }));
    expect(within(sidebar()).getByRole("button", { name: "Quick Design: Beam" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });
});
