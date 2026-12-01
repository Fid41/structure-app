import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { DISABLED_BUTTON_CLASSES } from "../../components/Button";
import structuralguide from "../../api/generated/fixtures/quick-beam-structuralguide.json";
import { AppProviders } from "../../test/AppProviders";
import type { QuickBeamRequest, QuickBeamResponse } from "../quick-beam/formModel";
import { resetQuickBeamStore, useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { AppShell } from "./AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";

const MODEL_REASON = "Available when you create a building model (spec 10+)";
const NO_PROJECT_REASON = "Open a project first";
// Without a project Validate and Analyse say so (spec 12 step 2).
const ACTION_REASONS: [string, string][] = [
  ["Validate", NO_PROJECT_REASON],
  ["Analyse", NO_PROJECT_REASON],
  ["Design", MODEL_REASON],
  ["Re-run out-of-date", NO_PROJECT_REASON],
  ["PDF", "Run a design first"],
];

function toolbar(): HTMLElement {
  return screen.getByRole("toolbar", { name: "Model actions" });
}

function showQuickBeamResult(): void {
  useLayoutStore.setState({ dockTab: "calc" }); // a submit shows the result there
  useQuickBeamStore.setState({
    result: structuralguide.response as QuickBeamResponse,
    resultRequest: structuralguide.request as QuickBeamRequest,
  });
}

beforeEach(() => {
  resetQuickBeamStore();
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
});

function sidebar(): HTMLElement {
  return screen.getByRole("navigation", { name: "Sidebar" });
}

describe("AppShell", () => {
  it("has every top bar action present, disabled and described by its reason", () => {
    render(<AppShell />, { wrapper: AppProviders });
    for (const [name, reason] of ACTION_REASONS) {
      const button = within(toolbar()).getByRole("button", { name });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription(reason);
      // Not wired yet (their specs): neutral disabled look, never the accent fill.
      expect(button).toHaveClass(...DISABLED_BUTTON_CLASSES.split(" "));
      expect(button).not.toHaveClass("bg-accent");
    }
    expect(screen.getByLabelText("Storey")).toBeDisabled();
  });

  it("shows the reason as a tooltip when a disabled action's wrapper gets keyboard focus", async () => {
    render(<AppShell />, { wrapper: AppProviders });
    for (const [name, reason] of [ACTION_REASONS[0], ACTION_REASONS[4]] as [string, string][]) {
      const wrapper = within(toolbar()).getByRole("button", { name }).parentElement;
      if (!wrapper) throw new Error("no wrapper");
      expect(wrapper).toHaveAttribute("tabindex", "0");
      fireEvent.focus(wrapper);
      expect(await screen.findByRole("tooltip")).toHaveTextContent(reason);
      fireEvent.blur(wrapper);
      await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
    }
  });

  it("enables PDF while a quick beam result is shown; it opens the Export PDF dialog", () => {
    showQuickBeamResult();
    render(<AppShell />, { wrapper: AppProviders });
    const pdf = within(toolbar()).getByRole("button", { name: "PDF" });
    expect(pdf).toBeEnabled();
    expect(pdf).not.toHaveAccessibleDescription("Run a design first");
    for (const name of ["Validate", "Analyse", "Design", "Re-run out-of-date"]) {
      expect(within(toolbar()).getByRole("button", { name })).toBeDisabled();
    }
    fireEvent.click(pdf);
    const dialog = screen.getByRole("dialog", { name: "Export calc sheet" });
    expect(within(dialog).getByRole("button", { name: "Export" })).toBeEnabled();
  });

  it("opens the same dialog from the calc panel's Export PDF", () => {
    showQuickBeamResult();
    render(<AppShell />, { wrapper: AppProviders });
    fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
    expect(screen.getAllByRole("dialog", { name: "Export calc sheet" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(useQuickBeamStore.getState().exportOpen).toBe(false);
  });

  it("disables PDF again when there is no result", () => {
    render(<AppShell />, { wrapper: AppProviders });
    expect(within(toolbar()).getByRole("button", { name: "PDF" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Export PDF" })).not.toBeInTheDocument();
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

  it("opens the drawer on the Model check from the status bar, and closes it", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const check = within(screen.getByRole("contentinfo")).getByRole("button", {
      name: "Model check: not checked yet",
    });

    fireEvent.click(check);
    const drawer = screen.getByRole("region", { name: "Problems" });
    expect(within(drawer).getByRole("tab", { name: "Model check (0)" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "Close Problems" }));
    expect(screen.queryByRole("region", { name: "Problems" })).not.toBeInTheDocument();
  });

  it("shows status items with glyphs, not colour alone", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const bar = screen.getByRole("contentinfo");
    expect(bar).toHaveTextContent("– Not checked");
    expect(bar).toHaveTextContent("⟳ 0 out of date");
    expect(bar).toHaveTextContent("✗ Fails 0");
  });
});
