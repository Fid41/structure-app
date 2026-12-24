import type { MainView } from "./layoutStore";

/** The ribbon tabs (spec 28, Figma 21d), in order. */
export type RibbonTabId =
  | "file"
  | "home"
  | "gridsStoreys"
  | "columns"
  | "beams"
  | "slabs"
  | "walls"
  | "foundations"
  | "loads"
  | "analysis"
  | "design"
  | "detailing"
  | "reports";

export interface RibbonTabDef {
  id: RibbonTabId;
  label: string;
  /** The page a click shows (founder, spec 28: the tabs whose tools work on the plan); the
   * other tabs leave the page alone and their commands open pages. */
  view: MainView | null;
}

export const RIBBON_TABS: readonly RibbonTabDef[] = [
  { id: "file", label: "File", view: null },
  { id: "home", label: "Home", view: "canvas" },
  { id: "gridsStoreys", label: "Grid & Storeys", view: null },
  { id: "columns", label: "Columns", view: "canvas" },
  { id: "beams", label: "Beams", view: "canvas" },
  { id: "slabs", label: "Slabs", view: "canvas" },
  { id: "walls", label: "Walls", view: "canvas" },
  { id: "foundations", label: "Foundations", view: "canvas" },
  { id: "loads", label: "Loads", view: "loads" },
  { id: "analysis", label: "Analysis", view: null },
  { id: "design", label: "Design", view: null },
  { id: "detailing", label: "Detailing", view: null },
  { id: "reports", label: "Reports", view: null },
];

/** The member tabs: a user's selection of a member switches to its tab (contextual tab). */
export const MEMBER_TABS: readonly RibbonTabId[] = [
  "columns",
  "beams",
  "slabs",
  "walls",
  "foundations",
];

/** Without an open project only File (New, Open) and Home (Quick Design) work. */
export function ribbonTabEnabled(tab: RibbonTabId, projectOpen: boolean): boolean {
  return projectOpen || tab === "file" || tab === "home";
}

export interface PageDef {
  label: string;
  view: MainView;
  /** The ribbon tab Ctrl+n selects with the page. */
  owner: RibbonTabId;
}

/** The pages Ctrl+1…Ctrl+9 open, in order (unchanged by spec 28). */
export const PAGES: readonly PageDef[] = [
  { label: "Project", view: "projectSetup", owner: "file" },
  { label: "Grids", view: "grids", owner: "gridsStoreys" },
  { label: "Storeys", view: "storeys", owner: "gridsStoreys" },
  { label: "Elements", view: "canvas", owner: "home" },
  { label: "Loads", view: "loads", owner: "loads" },
  { label: "Soils", view: "soils", owner: "foundations" },
  { label: "Results", view: "results", owner: "analysis" },
  { label: "Drawings", view: "drawings", owner: "detailing" },
  { label: "Reports", view: "reports", owner: "reports" },
];

/** Without an open project only Project (the Start screen) can be shown. */
export function pageEnabled(page: PageDef, projectOpen: boolean): boolean {
  return projectOpen || page.view === "projectSetup";
}

export const NO_PROJECT_REASON = "Open a project first";
