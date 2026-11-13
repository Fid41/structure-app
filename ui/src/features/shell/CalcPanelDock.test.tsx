import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { CalcPanelDock } from "./CalcPanelDock";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "./layoutStore";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

function handle(): HTMLElement {
  return screen.getByRole("separator", { name: "Resize calc panel" });
}

function panel(): HTMLElement {
  return screen.getByRole("complementary", { name: "Calc panel" });
}

describe("CalcPanelDock", () => {
  it("opens at the default width with the resize limits exposed", () => {
    render(<CalcPanelDock />, { wrapper: AppProviders });
    expect(panel()).toHaveStyle({ width: "360px" });
    expect(handle()).toHaveAttribute("aria-valuenow", "360");
    expect(handle()).toHaveAttribute("aria-valuemin", "280");
    expect(handle()).toHaveAttribute("aria-valuemax", "640");
  });

  it("resizes with the arrow keys and stops at 280 and 640 px", () => {
    render(<CalcPanelDock />, { wrapper: AppProviders });

    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    expect(handle()).toHaveAttribute("aria-valuenow", "376");
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    expect(handle()).toHaveAttribute("aria-valuenow", "360");

    fireEvent.keyDown(handle(), { key: "End" });
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    expect(panel()).toHaveStyle({ width: "640px" });

    fireEvent.keyDown(handle(), { key: "Home" });
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    expect(panel()).toHaveStyle({ width: "280px" });
  });

  it("resizes by dragging the left edge, clamped, and saves on release", () => {
    render(<CalcPanelDock />, { wrapper: AppProviders });

    fireEvent.pointerDown(handle(), { clientX: 1000 });
    fireEvent.pointerMove(window, { clientX: 900 });
    expect(panel()).toHaveStyle({ width: "460px" });

    fireEvent.pointerMove(window, { clientX: 100 });
    expect(panel()).toHaveStyle({ width: "640px" });
    expect(useLayoutStore.getState().calcPanelWidth_px).toBe(360);

    fireEvent.pointerMove(window, { clientX: 1200 });
    fireEvent.pointerUp(window);
    expect(panel()).toHaveStyle({ width: "280px" });
    expect(useLayoutStore.getState().calcPanelWidth_px).toBe(280);
  });

  it("collapses to a rail and expands again", () => {
    render(<CalcPanelDock />, { wrapper: AppProviders });

    fireEvent.click(screen.getByRole("button", { name: "Collapse calc panel (Ctrl+J)" }));
    expect(panel()).toHaveAttribute("data-open", "false");
    expect(screen.queryByRole("separator")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Expand calc panel (Ctrl+J)" }));
    expect(panel()).toHaveAttribute("data-open", "true");
  });

  it("remembers its width and collapsed state after a restart", async () => {
    const { unmount } = render(<CalcPanelDock />, { wrapper: AppProviders });
    fireEvent.keyDown(handle(), { key: "End" });
    fireEvent.click(screen.getByRole("button", { name: "Collapse calc panel (Ctrl+J)" }));
    const saved = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    unmount();

    // Restart: fresh in-memory state, then hydrate from what was saved.
    useLayoutStore.setState(LAYOUT_DEFAULTS);
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, saved ?? "");
    await useLayoutStore.persist.rehydrate();
    render(<CalcPanelDock />, { wrapper: AppProviders });

    expect(panel()).toHaveAttribute("data-open", "false");
    fireEvent.click(screen.getByRole("button", { name: "Expand calc panel (Ctrl+J)" }));
    expect(panel()).toHaveStyle({ width: "640px" });
  });
});
