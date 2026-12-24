import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import structuralguide from "../../api/generated/fixtures/quick-beam-structuralguide.json";
import { AppProviders } from "../../test/AppProviders";
import { ribbonCommand } from "../../test/tabs";
import type { QuickBeamRequest, QuickBeamResponse } from "../quick-beam/formModel";
import { resetQuickBeamStore, useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { AppShell } from "./AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";

const NO_PROJECT_REASON = "Open a project first";
// Spec 28: the model actions live in the ribbon (Analysis | Run, Design | Run, File | Exchange,
// Reports | Export); without a project their tabs say why, the calc sheet PDF says its own.
const MODEL_TABS = ["Analysis", "Design", "Reports"];

function pdf(): HTMLElement {
  return ribbonCommand("File", "Calc sheet PDF");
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
  it("without a project the model action tabs and the PDF are disabled and say why", () => {
    render(<AppShell />, { wrapper: AppProviders });
    const tabs = screen.getByRole("tablist", { name: "Ribbon tabs" });
    for (const name of MODEL_TABS) {
      const tab = within(tabs).getByRole("tab", { name });
      expect(tab).toHaveAttribute("aria-disabled", "true");
      fireEvent.click(tab);
      expect(screen.queryByRole("toolbar", { name: `${name} tools` })).toBeNull();
    }
    const button = pdf();
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription("Run a design first");
    // The storey picker sits on the plan; the Start screen has none.
    expect(screen.queryByLabelText("Storey")).toBeNull();
  });

  it("shows the reason as a tooltip when a disabled tab or the PDF wrapper gets keyboard focus", async () => {
    render(<AppShell />, { wrapper: AppProviders });
    const analysis = within(screen.getByRole("tablist", { name: "Ribbon tabs" })).getByRole("tab", {
      name: "Analysis",
    });
    const wrapper = pdf().parentElement;
    if (!wrapper) throw new Error("no wrapper");
    expect(wrapper).toHaveAttribute("tabindex", "0");
    for (const [target, reason] of [
      [analysis, NO_PROJECT_REASON],
      [wrapper, "Run a design first"],
    ] as [HTMLElement, string][]) {
      fireEvent.focus(target);
      expect(await screen.findByRole("tooltip")).toHaveTextContent(reason);
      fireEvent.blur(target);
      await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
    }
  });

  it("enables PDF while a quick beam result is shown; it opens the Export PDF dialog", () => {
    showQuickBeamResult();
    render(<AppShell />, { wrapper: AppProviders });
    const button = pdf();
    expect(button).toBeEnabled();
    expect(button).not.toHaveAccessibleDescription("Run a design first");
    fireEvent.click(button);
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
    expect(pdf()).toBeDisabled();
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
