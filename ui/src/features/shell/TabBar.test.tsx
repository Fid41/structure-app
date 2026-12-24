import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import session from "../../api/generated/fixtures/grids-storeys-session.json";
import { AppProviders } from "../../test/AppProviders";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";
import { TabBar, fitOf } from "./TabBar";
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
  it("lists the ribbon tabs in order, then Quick Design: Beam, the storey picker and the actions", () => {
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
    expect(screen.getByRole("button", { name: "Quick Design: Beam" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Storey" })).toBeInTheDocument();
    const actions = screen.getByRole("toolbar", { name: "Model actions" });
    expect(
      within(actions)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Validate", "Analyse", "Re-run out-of-date", "Design", "PDF"]);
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
    // From Quick Design (no ribbon there) any tab brings the plan back.
    useLayoutStore.setState({ mainView: "quickBeam" });
    fireEvent.click(tab("Analysis"));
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

  it("without a project only File and Quick Design work; File is the tab shown", () => {
    render(<Harness />, { wrapper: AppProviders });
    expect(tab("File")).not.toHaveAttribute("aria-disabled");
    expect(tab("File")).toHaveAttribute("aria-selected", "true");
    for (const label of LABELS.slice(1)) {
      expect(tab(label)).toHaveAttribute("aria-disabled", "true");
    }
    fireEvent.click(tab("Columns"));
    act(() => ctrl("6"));
    expect(useLayoutStore.getState().mainView).toBe("canvas");
    act(() => ctrl("1"));
    expect(useLayoutStore.getState().mainView).toBe("projectSetup");
    fireEvent.click(screen.getByRole("button", { name: "Quick Design: Beam" }));
    expect(useLayoutStore.getState().mainView).toBe("quickBeam");
    expect(screen.getByRole("button", { name: "Quick Design: Beam" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(tablist()).queryAllByRole("tab", { selected: true })).toHaveLength(0);
  });
});

describe("tab bar fitting", () => {
  // jsdom has no layout: the row's scroll width is modelled from what it shows. Full action
  // labels need 420 px, icons 200 px; each tab 95 px; Quick Design, picker and gaps 400 px;
  // More 70 px.
  let width = 0;
  let fontScale = 1;
  const saved = {
    client: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
    scroll: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth"),
  };
  const isBar = (el: HTMLElement) => el.dataset.testid === "tab-bar";
  beforeEach(() => {
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get(this: HTMLElement) {
        return isBar(this) ? width : 0;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", {
      configurable: true,
      get(this: HTMLElement) {
        if (!isBar(this)) return 0;
        const tabs = this.querySelectorAll('[role="tab"]').length;
        // Icon-only actions carry their name as aria-label (spec 12 step 2: the Analyse
        // reason mentions "Validate", so the text alone no longer tells).
        const labelled = this.querySelector('[aria-label="Validate"]') === null;
        const more = [...this.querySelectorAll("button")].some((b) => b.textContent === "More");
        // Until the web font has loaded the fallback font is wider (cold start).
        return (400 + tabs * 95 + (labelled ? 420 : 200) + (more ? 70 : 0)) * fontScale;
      },
    });
  });
  afterEach(() => {
    if (saved.client) Object.defineProperty(HTMLElement.prototype, "clientWidth", saved.client);
    if (saved.scroll) Object.defineProperty(HTMLElement.prototype, "scrollWidth", saved.scroll);
  });

  const bar = () => screen.getByTestId("tab-bar");

  it("a wide row (2100) shows every tab and the action labels", () => {
    width = 2100; // 400 + 13 × 95 + 420 = 2055
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(bar()).toHaveAttribute("data-fit-level", "0");
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(13);
    expect(screen.getByRole("button", { name: "Validate" })).toHaveTextContent("Validate");
    expect(screen.queryByRole("button", { name: "More" })).toBeNull();
    expect(bar().scrollWidth).toBeLessThanOrEqual(bar().clientWidth);
  });

  it("a narrower row first turns the actions into icons that keep their names", async () => {
    width = 1920; // 400 + 1235 + 420 = 2055 too wide; with icons 1835 fits
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(bar()).toHaveAttribute("data-fit-level", "1");
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(13);
    expect(screen.getByRole("button", { name: "Validate" })).toHaveTextContent("");
    const design = screen.getByRole("button", { name: "Design" });
    expect(design).toHaveTextContent("");
    // The tooltip names the action and its reason.
    act(() => (design.parentElement as HTMLElement).focus());
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Design: Validate the model first",
    );
    expect(bar().scrollWidth).toBeLessThanOrEqual(bar().clientWidth);
  });

  it("at 1366 the last tabs move into More, which opens them", async () => {
    width = 1366; // icons + More 670; 7 tabs (665) fit, 8 (760) do not
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(bar()).toHaveAttribute("data-fit-level", "7");
    expect(
      within(tablist())
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(LABELS.slice(0, 7));
    expect(bar().scrollWidth).toBeLessThanOrEqual(bar().clientWidth);
    const more = screen.getByRole("button", { name: "More" });
    fireEvent.keyDown(more, { key: "Enter" });
    const menu = await screen.findByRole("menu");
    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((m) => m.textContent),
    ).toEqual(LABELS.slice(7));
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Loads/ }));
    expect(useLayoutStore.getState().ribbonTab).toBe("loads");
    expect(useLayoutStore.getState().mainView).toBe("loads");
    // A tab under More marks More as the active place.
    expect(screen.getByRole("button", { name: "More" }).className).toContain("border-accent");
  });

  it("a 1915 px window at 125 % (1532 CSS px): actions as icons, the last 4 tabs under More", () => {
    width = Math.round(1915 / 1.25);
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    // 400 + 9 × 95 + 200 + 70 = 1525 ≤ 1532
    expect(bar()).toHaveAttribute("data-fit-level", "5");
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(9);
    expect(bar().scrollWidth).toBeLessThanOrEqual(bar().clientWidth);
  });

  it("a 1915 px window at 150 % (1277 CSS px): folds only as many tabs as it must", () => {
    width = Math.round(1915 / 1.5);
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    // 400 + 6 × 95 + 200 + 70 = 1240 ≤ 1277; one more tab (1335) would not fit.
    expect(bar()).toHaveAttribute("data-fit-level", "8");
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(6);
    expect(bar().scrollWidth).toBeLessThanOrEqual(bar().clientWidth);
    expect(bar().scrollWidth + 95).toBeGreaterThan(bar().clientWidth);
  });

  it("fits again when the web font has loaded (no extra fold left from the fallback font)", async () => {
    // A cold start: measured with the wider fallback font, so the actions turn to icons.
    const fonts = Object.assign(new EventTarget(), { ready: new Promise<never>(() => undefined) });
    Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
    width = 2100;
    fontScale = 1.1;
    openProject();
    render(<Harness />, { wrapper: AppProviders });
    expect(Number(bar().dataset.fitLevel)).toBeGreaterThan(0);
    // Inter arrives: the row is measured again from the start.
    fontScale = 1;
    act(() => {
      fonts.dispatchEvent(new Event("loadingdone"));
    });
    expect(bar()).toHaveAttribute("data-fit-level", "0");
    expect(within(tablist()).getAllByRole("tab")).toHaveLength(13);
    expect(screen.queryByRole("button", { name: "More" })).toBeNull();
    Reflect.deleteProperty(document, "fonts");
    fontScale = 1;
  });

  it("fit levels: actions first, then one tab at a time", () => {
    expect(fitOf(0)).toEqual({ iconActions: false, overflowCount: 0 });
    expect(fitOf(1)).toEqual({ iconActions: true, overflowCount: 0 });
    expect(fitOf(3)).toEqual({ iconActions: true, overflowCount: 2 });
  });
});
