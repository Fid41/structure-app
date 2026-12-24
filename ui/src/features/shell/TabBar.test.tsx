import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import session from "../../api/generated/fixtures/grids-storeys-session.json";
import { AppProviders } from "../../test/AppProviders";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";
import { TabBar } from "./TabBar";
import { PAGES, RIBBON_TABS } from "./tabs";
import { useShellShortcuts } from "./useShellShortcuts";

const LABELS = [
  "File",
  "Home",
  "Grid & Storeys",
  "Columns",
  "Beams",
  "Slabs",
  "Walls",
  "Foundations",
  "Loads",
  "Analysis",
  "Design",
  "Detailing",
  "Reports",
];
const PAGE_VIEWS = [
  "projectSetup",
  "grids",
  "storeys",
  "canvas",
  "loads",
  "soils",
  "results",
  "drawings",
  "reports",
];
const PAGE_OWNERS = [
  "File",
  "Grid & Storeys",
  "Grid & Storeys",
  "Home",
  "Loads",
  "Foundations",
  "Analysis",
  "Detailing",
  "Reports",
];

function openProject(): void {
  const step = session.steps[0];
  if (!step) throw new Error("missing recorded step");
  const response = step.response as Record<string, unknown>;
  const opened = Object.fromEntries(Object.entries(response).filter(([k]) => k !== "view"));
  useProjectStore.setState({ opened: { ...opened, notice: null } as never });
}

function Harness() {
  useShellShortcuts();
  return <TabBar />;
}

const tablist = () => screen.getByRole("tablist", { name: "Ribbon tabs" });
const tab = (name: string) => within(tablist()).getByRole("tab", { name });
const ctrl = (key: string) => fireEvent.keyDown(window, { key, ctrlKey: true });

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetProjectStore();
});

describe("tab bar", () => {
  it("lists the 13 ribbon tabs in order, text only; nothing else in the row", () => {
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(
      within(tablist())
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(LABELS);
    expect(RIBBON_TABS.map((t) => t.label)).toEqual(LABELS);
    // File keeps its filled brand look at the start of the row
    expect(tab("File").className).toContain("bg-brand-primary");
    // Spec 28 (founder): no icons on the tabs; Quick Design, the storey picker and the model
    // actions moved into the ribbon and the plan; no More menu.
    expect(tablist().querySelector("svg")).toBeNull();
    const bar = screen.getByTestId("tab-bar");
    expect(within(bar).queryByRole("button", { name: "Quick Design: Beam" })).toBeNull();
    expect(within(bar).queryByRole("combobox", { name: "Storey" })).toBeNull();
    expect(within(bar).queryByRole("toolbar")).toBeNull();
    expect(within(bar).queryByRole("button", { name: "More" })).toBeNull();
  });

  it("a tab click chooses the ribbon; the plan tabs show the plan, the others keep the page", () => {
    openProject();
    useLayoutStore.setState({ mainView: "grids" });
    render(<Harness />, { wrapper: AppProviders });
    const shows: Record<string, string> = {
      Home: "canvas",
      Columns: "canvas",
      Beams: "canvas",
      Slabs: "canvas",
      Walls: "canvas",
      Foundations: "canvas",
      Loads: "loads",
    };
    for (const label of LABELS) {
      useLayoutStore.setState({ mainView: "grids" });
      fireEvent.click(tab(label));
      expect(useLayoutStore.getState().mainView, label).toBe(shows[label] ?? "grids");
      expect(tab(label)).toHaveAttribute("aria-selected", "true");
      for (const other of LABELS.filter((l) => l !== label)) {
        expect(tab(other)).toHaveAttribute("aria-selected", "false");
      }
    }
    expect(tab("Reports").className).toContain("border-brand-primary");
    expect(tab("Home").className).not.toContain("border-brand-primary");
    // In Quick Design the ribbon shows: a tab without a page changes only the ribbon.
    useLayoutStore.setState({ mainView: "quickBeam" });
    fireEvent.click(tab("Analysis"));
    expect(useLayoutStore.getState().mainView).toBe("quickBeam");
    fireEvent.click(tab("Beams"));
    expect(useLayoutStore.getState().mainView).toBe("canvas");
  });

  it("Ctrl+1…Ctrl+9 open the same pages as before and select each page's tab", () => {
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(PAGES.map((p) => p.view)).toEqual(PAGE_VIEWS);
    PAGE_VIEWS.forEach((view, index) => {
      act(() => ctrl(String(index + 1)));
      expect(useLayoutStore.getState().mainView).toBe(view);
      expect(tab(PAGE_OWNERS[index] ?? "")).toHaveAttribute("aria-selected", "true");
    });
    // Other Ctrl shortcuts are unchanged.
    act(() => ctrl("b"));
    expect(useLayoutStore.getState().sidebarCollapsed).toBe(true);
  });

  it("without a project only File and Home work; File is the tab shown", () => {
    useLayoutStore.setState({ ribbonTab: "file" }); // as AppShell sets when no project is open
    render(<Harness />, { wrapper: AppProviders });
    expect(tab("File")).not.toHaveAttribute("aria-disabled");
    expect(tab("File")).toHaveAttribute("aria-selected", "true");
    expect(tab("Home")).not.toHaveAttribute("aria-disabled");
    for (const label of LABELS.slice(2)) {
      expect(tab(label)).toHaveAttribute("aria-disabled", "true");
    }
    fireEvent.click(tab("Columns"));
    expect(tab("File")).toHaveAttribute("aria-selected", "true");
    act(() => ctrl("6"));
    expect(useLayoutStore.getState().mainView).toBe("canvas");
    act(() => ctrl("1"));
    expect(useLayoutStore.getState().mainView).toBe("projectSetup");
    // Home holds Quick Design (Start from); choosing it keeps the Start screen behind.
    fireEvent.click(tab("Home"));
    expect(tab("Home")).toHaveAttribute("aria-selected", "true");
    expect(useLayoutStore.getState().mainView).toBe("projectSetup");
  });
});

describe("tab bar fitting", () => {
  // jsdom has no layout: each tab is modelled at 7.2 px a character plus 20 px of padding
  // (IBM Plex Sans 14 px, px-2.5), the File tab 4 px more for its margin: 912 px in all.
  let width = 0;
  const scrolled = new WeakMap<Element, number>();
  const saved = {
    client: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
    scroll: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth"),
    left: Object.getOwnPropertyDescriptor(Element.prototype, "scrollLeft"),
    by: Object.getOwnPropertyDescriptor(Element.prototype, "scrollBy"),
  };
  const isRow = (el: Element) => el.getAttribute("role") === "tablist";
  const rowWidth = (el: Element) =>
    [...el.querySelectorAll('[role="tab"]')].reduce(
      (sum, t) =>
        sum + (t.textContent ?? "").length * 7.2 + 20 + (t.textContent === "File" ? 4 : 0),
      0,
    );
  beforeEach(() => {
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get(this: HTMLElement) {
        return isRow(this) ? width : 0;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", {
      configurable: true,
      get(this: HTMLElement) {
        return isRow(this) ? Math.max(width, rowWidth(this)) : 0;
      },
    });
    Object.defineProperty(Element.prototype, "scrollLeft", {
      configurable: true,
      get(this: Element) {
        return scrolled.get(this) ?? 0;
      },
    });
    Object.defineProperty(Element.prototype, "scrollBy", {
      configurable: true,
      value(this: HTMLElement, options: ScrollToOptions) {
        const max = this.scrollWidth - this.clientWidth;
        const left = Math.min(max, Math.max(0, (scrolled.get(this) ?? 0) + (options.left ?? 0)));
        scrolled.set(this, left);
        this.dispatchEvent(new Event("scroll"));
      },
    });
  });
  afterEach(() => {
    if (saved.client) Object.defineProperty(HTMLElement.prototype, "clientWidth", saved.client);
    if (saved.scroll) Object.defineProperty(HTMLElement.prototype, "scrollWidth", saved.scroll);
    if (saved.left) Object.defineProperty(Element.prototype, "scrollLeft", saved.left);
    else Reflect.deleteProperty(Element.prototype, "scrollLeft");
    if (saved.by) Object.defineProperty(Element.prototype, "scrollBy", saved.by);
    else Reflect.deleteProperty(Element.prototype, "scrollBy");
  });

  for (const w of [1366, 1440]) {
    it(`at ${w} px every tab is shown, with no arrows and no More menu`, () => {
      width = w;
      openProject();
      render(<Harness />, { wrapper: AppProviders });
      expect(within(tablist()).getAllByRole("tab")).toHaveLength(13);
      expect(tablist().scrollWidth).toBeLessThanOrEqual(tablist().clientWidth);
      expect(screen.queryByRole("button", { name: /Scroll tabs/ })).toBeNull();
      expect(screen.queryByRole("button", { name: "More" })).toBeNull();
    });
  }

  it("below the fit the row scrolls with arrow buttons; every tab stays a tab", () => {
    width = 600;
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(13);
    expect(screen.queryByRole("button", { name: "Scroll tabs left" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Scroll tabs right" }));
    expect(tablist().scrollLeft).toBe(200);
    expect(screen.getByRole("button", { name: "Scroll tabs left" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Scroll tabs right" }));
    // 912 - 600 = 312: the end is reached and the right arrow goes.
    expect(tablist().scrollLeft).toBeCloseTo(312, 0);
    expect(screen.queryByRole("button", { name: "Scroll tabs right" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Scroll tabs left" }));
    expect(tablist().scrollLeft).toBeCloseTo(112, 0);
    expect(screen.queryByRole("menu")).toBeNull();
  });
});
