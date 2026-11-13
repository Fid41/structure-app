import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { DISABLED_BUTTON_CLASSES } from "../../components/Button";
import { AppProviders } from "../../test/AppProviders";
import { AppShell } from "./AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

function sidebar(): HTMLElement {
  return screen.getByRole("navigation", { name: "Sidebar" });
}

describe("AppShell", () => {
  it("has every top bar action present and disabled", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const toolbar = screen.getByRole("toolbar", { name: "Model actions" });
    for (const name of ["Validate", "Analyse", "Design", "Re-run out-of-date", "PDF"]) {
      const button = within(toolbar).getByRole("button", { name });
      expect(button).toBeDisabled();
      // Not wired yet (their specs): neutral disabled look, never the accent fill.
      expect(button).toHaveClass(...DISABLED_BUTTON_CLASSES.split(" "));
      expect(button).not.toHaveClass("bg-accent");
    }
    expect(screen.getByLabelText("Storey")).toBeDisabled();
  });

  it("toggles the sidebar with Ctrl+B", () => {
    render(<AppShell />, { wrapper: AppProviders });
    fireEvent.keyDown(window, { key: "b", ctrlKey: true });
    expect(sidebar()).toHaveAttribute("data-collapsed", "true");
    fireEvent.keyDown(window, { key: "B", ctrlKey: true });
    expect(sidebar()).toHaveAttribute("data-collapsed", "false");
  });

  it("toggles the calc panel with Ctrl+J", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const calcPanel = screen.getByRole("complementary", { name: "Calc panel" });
    expect(calcPanel).toHaveAttribute("data-open", "true");
    fireEvent.keyDown(window, { key: "j", ctrlKey: true });
    expect(screen.getByRole("complementary", { name: "Calc panel" })).toHaveAttribute(
      "data-open",
      "false",
    );
    fireEvent.keyDown(window, { key: "J", ctrlKey: true });
    expect(screen.getByRole("complementary", { name: "Calc panel" })).toHaveAttribute(
      "data-open",
      "true",
    );
  });

  it("ignores B without Ctrl and Ctrl+Shift+B", () => {
    render(<AppShell />, { wrapper: AppProviders });
    fireEvent.keyDown(window, { key: "b" });
    fireEvent.keyDown(window, { key: "b", ctrlKey: true, shiftKey: true });
    expect(sidebar()).toHaveAttribute("data-collapsed", "false");
  });

  it("opens and closes the errors drawer from the status bar", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const errorsButton = within(screen.getByRole("contentinfo")).getByRole("button", {
      name: /Errors/,
    });

    fireEvent.click(errorsButton);
    expect(screen.getByRole("region", { name: "Errors" })).toBeInTheDocument();
    expect(errorsButton).toHaveAttribute("aria-expanded", "true");

    fireEvent.click(screen.getByRole("button", { name: "Close Errors" }));
    expect(screen.queryByRole("region", { name: "Errors" })).not.toBeInTheDocument();
  });

  it("shows status items with glyphs, not colour alone", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const bar = screen.getByRole("contentinfo");
    expect(bar).toHaveTextContent("✗ Errors 0");
    expect(bar).toHaveTextContent("⟳ Out of date 0");
    expect(bar).toHaveTextContent("✗ Fails 0");
  });
});
