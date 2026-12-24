import type { LucideIcon } from "lucide-react";
import {
  BarChart3,
  Boxes,
  BrickWall,
  Columns3,
  FileText,
  FolderOpen,
  Grid2x2,
  Grid3x3,
  House,
  Minus,
  PencilRuler,
  SquareDashedBottom,
  Weight,
  Wrench,
} from "lucide-react";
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
  icon: LucideIcon;
  /** The page a click shows (founder, spec 28: the tabs whose tools work on the plan); the
   * other tabs leave the page alone and their commands open pages. */
  view: MainView | null;
}

export const RIBBON_TABS: readonly RibbonTabDef[] = [
  { id: "file", label: "File", icon: FolderOpen, view: null },
  { id: "home", label: "Home", icon: House, view: "canvas" },
  { id: "gridsStoreys", label: "Grid & Storeys", icon: Grid3x3, view: null },
  { id: "columns", label: "Columns", icon: Columns3, view: "canvas" },
  { id: "beams", label: "Beams", icon: Minus, view: "canvas" },
  { id: "slabs", label: "Slabs", icon: Grid2x2, view: "canvas" },
  { id: "walls", label: "Walls", icon: BrickWall, view: "canvas" },
  { id: "foundations", label: "Foundations", icon: SquareDashedBottom, view: "canvas" },
  { id: "loads", label: "Loads", icon: Weight, view: "loads" },
  { id: "analysis", label: "Analysis", icon: BarChart3, view: null },
  { id: "design", label: "Design", icon: Wrench, view: null },
  { id: "detailing", label: "Detailing", icon: PencilRuler, view: null },
  { id: "reports", label: "Reports", icon: FileText, view: null },
];

/** The member tabs: a user's selection of a member switches to its tab (contextual tab). */
export const MEMBER_TABS: readonly RibbonTabId[] = [
  "columns",
  "beams",
  "slabs",
  "walls",
  "foundations",
];

/** Without an open project only File works (it holds New and Open). */
export function ribbonTabEnabled(tab: RibbonTabId, projectOpen: boolean): boolean {
  return projectOpen || tab === "file";
}

export interface PageDef {
  label: string;
  icon: LucideIcon;
  view: MainView;
  /** The ribbon tab Ctrl+n selects with the page. */
  owner: RibbonTabId;
}

/** The pages Ctrl+1…Ctrl+9 open, in order (unchanged by spec 28). */
export const PAGES: readonly PageDef[] = [
  { label: "Project", icon: FolderOpen, view: "projectSetup", owner: "file" },
  { label: "Grids", icon: Grid3x3, view: "grids", owner: "gridsStoreys" },
  { label: "Storeys", icon: Grid3x3, view: "storeys", owner: "gridsStoreys" },
  { label: "Elements", icon: Boxes, view: "canvas", owner: "home" },
  { label: "Loads", icon: Weight, view: "loads", owner: "loads" },
  { label: "Soils", icon: SquareDashedBottom, view: "soils", owner: "foundations" },
  { label: "Results", icon: BarChart3, view: "results", owner: "analysis" },
  { label: "Drawings", icon: PencilRuler, view: "drawings", owner: "detailing" },
  { label: "Reports", icon: FileText, view: "reports", owner: "reports" },
];

/** Without an open project only Project (the Start screen) can be shown. */
export function pageEnabled(page: PageDef, projectOpen: boolean): boolean {
  return projectOpen || page.view === "projectSetup";
}

export const NO_PROJECT_REASON = "Open a project first";
