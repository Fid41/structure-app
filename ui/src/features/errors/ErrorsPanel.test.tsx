import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { resetErrorStore, useErrorStore } from "./errorStore";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  window.localStorage.clear();
});

function statusBar(): HTMLElement {
  return screen.getByRole("contentinfo");
}

// Spec 12 step 2: the panel is the drawer's Messages tab; the status bar shows Messages
// only while there are any (the model check has its own item).
const messages = () => within(statusBar()).queryByRole("button", { name: /^Messages/ });

describe("Errors panel", () => {
  it("is empty and closed with no errors", () => {
    render(<AppShell />, { wrapper: AppProviders });
    expect(messages()).toBeNull();
    expect(useLayoutStore.getState().bottomDrawerOpen).toBe(false);
    act(() => useLayoutStore.getState().openDrawer("messages"));
    expect(screen.getByText("No errors.")).toBeInTheDocument();
  });

  it("opens by itself on a new error, newest first, with source and count; no pop-up", () => {
    render(<AppShell />, { wrapper: AppProviders });
    act(() => {
      useErrorStore.getState().report("Quick beam", "first");
      useErrorStore.getState().report("Export PDF", "second");
    });
    expect(useLayoutStore.getState().bottomDrawerOpen).toBe(true);
    const items = within(screen.getByRole("list", { name: "Errors" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Export PDF");
    expect(items[0]).toHaveTextContent("second");
    expect(items[1]).toHaveTextContent("Quick beam");
    expect(useLayoutStore.getState().drawerTab).toBe("messages");
    expect(messages()).toHaveTextContent("Messages 2");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("dismisses one error and clears all", () => {
    render(<AppShell />, { wrapper: AppProviders });
    act(() => {
      useErrorStore.getState().report("Quick beam", "first");
      useErrorStore.getState().report("Calc panel", "second");
    });
    fireEvent.click(screen.getByRole("button", { name: "Dismiss: second" }));
    expect(messages()).toHaveTextContent("Messages 1");
    expect(screen.queryByText("second")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(messages()).toBeNull();
    expect(screen.getByText("No errors.")).toBeInTheDocument();
  });

  it("clears one source's errors only", () => {
    useErrorStore.getState().report("Quick beam", "a");
    useErrorStore.getState().report("Export PDF", "b");
    useErrorStore.getState().clearSource("Quick beam");
    expect(useErrorStore.getState().errors.map((e) => e.message)).toEqual(["b"]);
  });
});
