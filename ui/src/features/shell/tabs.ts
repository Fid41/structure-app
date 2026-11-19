import type { LucideIcon } from "lucide-react";
import {
  Boxes,
  FileText,
  FolderOpen,
  Grid3x3,
  Layers,
  Layers2,
  ListChecks,
  PencilRuler,
  Weight,
} from "lucide-react";
import type { MainView } from "./layoutStore";

export type TabId =
  | "project"
  | "grids"
  | "storeys"
  | "elements"
  | "loads"
  | "soils"
  | "results"
  | "drawings"
  | "reports";

export interface TabDef {
  id: TabId;
  label: string;
  icon: LucideIcon;
  view: MainView;
}

/** The page tabs in order (ui-context.md §3); Ctrl+1…Ctrl+9 follow this order. Project shows
 * the setup form (the Start screen while no project is open); Elements is the plan canvas. */
export const TABS: readonly TabDef[] = [
  { id: "project", label: "Project", icon: FolderOpen, view: "projectSetup" },
  { id: "grids", label: "Grids", icon: Grid3x3, view: "grids" },
  { id: "storeys", label: "Storeys", icon: Layers2, view: "storeys" },
  { id: "elements", label: "Elements", icon: Boxes, view: "canvas" },
  { id: "loads", label: "Loads", icon: Weight, view: "loads" },
  { id: "soils", label: "Soils", icon: Layers, view: "soils" },
  { id: "results", label: "Results", icon: ListChecks, view: "results" },
  { id: "drawings", label: "Drawings", icon: PencilRuler, view: "drawings" },
  { id: "reports", label: "Reports", icon: FileText, view: "reports" },
];

/** The tab a main view belongs to; none for Quick Design. */
export function tabOf(view: MainView): TabId | null {
  if (view === "newProject") return "project";
  return TABS.find((tab) => tab.view === view)?.id ?? null;
}

/** Without an open project only Project (the Start screen) can be shown. */
export function tabEnabled(tab: TabId, projectOpen: boolean): boolean {
  return projectOpen || tab === "project";
}

export const NO_PROJECT_REASON = "Open a project first";
