import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { LAYOUT_DEFAULTS, LAYOUT_STORAGE_KEY, useLayoutStore } from "./layoutStore";
import { Sidebar } from "./Sidebar";

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

const sidebar = () => screen.getByRole("navigation", { name: "Sidebar" });
const handle = () => screen.getByRole("separator", { name: "Resize sidebar" });

describe("Sidebar resize", () => {
  it("opens at 256 px with the limits exposed on a focusable handle", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    expect(sidebar()).toHaveStyle({ width: "256px" });
    expect(handle()).toHaveAttribute("aria-valuenow", "256");
    expect(handle()).toHaveAttribute("aria-valuemin", "200");
    expect(handle()).toHaveAttribute("aria-valuemax", "480");
    expect(handle()).toHaveAttribute("aria-orientation", "vertical");
    expect(handle()).toHaveAttribute("aria-controls", sidebar().id);
    expect(handle().tabIndex).toBe(0);
  });

  it("resizes with the keyboard: → wider, ← narrower, Home / End to the limits", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    expect(sidebar()).toHaveStyle({ width: "272px" });
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    expect(handle()).toHaveAttribute("aria-valuenow", "240");
    fireEvent.keyDown(handle(), { key: "End" });
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    expect(handle()).toHaveAttribute("aria-valuenow", "480");
    fireEvent.keyDown(handle(), { key: "Home" });
    fireEvent.keyDown(handle(), { key: "ArrowLeft" });
    expect(handle()).toHaveAttribute("aria-valuenow", "200");
  });

  it("resizes by dragging the right edge, clamped, live, and saves on release", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.pointerDown(handle(), { clientX: 256 });
    fireEvent.pointerMove(window, { clientX: 356 });
    expect(sidebar()).toHaveStyle({ width: "356px" }); // live while dragging
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(256); // not saved yet
    fireEvent.pointerMove(window, { clientX: 2000 });
    expect(sidebar()).toHaveStyle({ width: "480px" });
    fireEvent.pointerUp(window);
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(480);
    fireEvent.pointerDown(handle(), { clientX: 480 });
    fireEvent.pointerMove(window, { clientX: 0 });
    fireEvent.pointerUp(window);
    expect(useLayoutStore.getState().sidebarWidth_px).toBe(200);
  });

  it("remembers the width in ui.layout", () => {
    render(<Sidebar />, { wrapper: AppProviders });
    fireEvent.keyDown(handle(), { key: "ArrowRight" });
    const saved = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY) ?? "{}") as {
      state: Record<string, unknown>;
    };
    expect(saved.state.sidebarWidth_px).toBe(272);
  });

  it("has no handle when collapsed (a thin rail)", () => {
    useLayoutStore.setState({ sidebarCollapsed: true, sidebarWidth_px: 400 });
    render(<Sidebar />, { wrapper: AppProviders });
    expect(screen.queryByRole("separator", { name: "Resize sidebar" })).toBeNull();
    expect(sidebar().className).toContain("w-10");
    expect(sidebar().style.width).toBe("");
  });
});
