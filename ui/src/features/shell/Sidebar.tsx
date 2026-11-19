import type { LucideIcon } from "lucide-react";
import {
  Boxes,
  Calculator,
  FileText,
  FolderOpen,
  Grid3x3,
  Layers,
  ListChecks,
  PanelLeftClose,
  PanelLeftOpen,
  PencilRuler,
  Weight,
} from "lucide-react";
import { useId, type ReactElement } from "react";
import { IconButton } from "../../components/IconButton";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { ModelTree } from "../model-tree/ModelTree";
import { useProjectStore } from "../project/projectStore";
import {
  SIDEBAR_MAX_WIDTH_PX,
  SIDEBAR_MIN_WIDTH_PX,
  clampSidebarWidth,
  useLayoutStore,
  type MainView,
} from "./layoutStore";

interface Section {
  id: string;
  label: string;
  icon: LucideIcon;
}

/** Sections from ui-context.md §3. Project opens the project setup (the Start screen while
 * no project is open); the others open their screens in later specs. */
export const SIDEBAR_SECTIONS: readonly Section[] = [
  { id: "project", label: "Project", icon: FolderOpen },
  { id: "grids", label: "Grids & Storeys", icon: Grid3x3 },
  { id: "elements", label: "Elements", icon: Boxes },
  { id: "loads", label: "Loads", icon: Weight },
  { id: "soils", label: "Soils", icon: Layers },
  { id: "results", label: "Results", icon: ListChecks },
  { id: "drawings", label: "Drawings", icon: PencilRuler },
  { id: "reports", label: "Reports", icon: FileText },
];

/** Sections with their own screen; the rest show the canvas until their spec. Elements
 * shows the canvas and opens or closes the model tree (unit 3.5c). */
const SECTION_VIEW: Partial<Record<string, MainView>> = {
  project: "projectSetup",
  grids: "gridsStoreys",
  soils: "soils",
};

const ACTIVE = "bg-bg text-accent";

export function Sidebar() {
  const collapsed = useLayoutStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const mainView = useLayoutStore((state) => state.mainView);
  const setMainView = useLayoutStore((state) => state.setMainView);
  const modelTreeOpen = useLayoutStore((state) => state.modelTreeOpen);
  const setModelTreeOpen = useLayoutStore((state) => state.setModelTreeOpen);
  const projectOpen = useProjectStore((state) => state.opened !== null);
  const storedWidth_px = useLayoutStore((state) => state.sidebarWidth_px);
  const setSidebarWidth = useLayoutStore((state) => state.setSidebarWidth);
  const navId = useId();
  // The handle is on the right edge: moving right widens the sidebar (expanded only).
  const resize = useResizableWidth({
    stored_px: storedWidth_px,
    min_px: SIDEBAR_MIN_WIDTH_PX,
    max_px: SIDEBAR_MAX_WIDTH_PX,
    edge: "right",
    clamp: clampSidebarWidth,
    onCommit: setSidebarWidth,
  });
  const handle = (
    <ResizeHandle
      label="Resize sidebar"
      controls={navId}
      min_px={SIDEBAR_MIN_WIDTH_PX}
      max_px={SIDEBAR_MAX_WIDTH_PX}
      edge="right"
      resize={resize}
    />
  );
  // With the model tree open the sections fold into a row of icons at the top and the
  // tree takes the rest of the height (founder, unit 3.5c); closing it restores the list.
  const treeShown = !collapsed && modelTreeOpen && projectOpen;
  const iconsOnly = collapsed || treeShown;
  const quickBeamActive = mainView === "quickBeam";

  const withTooltip = (label: string, button: ReactElement) =>
    iconsOnly ? <Tooltip content={label}>{button}</Tooltip> : button;

  const sectionButton = ({ id, label, icon: Icon }: Section) => {
    const isElements = id === "elements";
    const active = SECTION_VIEW[id] === mainView || (isElements && treeShown);
    const tooltip = isElements && treeShown ? "Elements: close the model tree" : label;
    return withTooltip(
      tooltip,
      <button
        type="button"
        aria-label={iconsOnly ? label : undefined}
        aria-current={SECTION_VIEW[id] === mainView ? "page" : undefined}
        aria-expanded={isElements && projectOpen ? modelTreeOpen : undefined}
        onClick={() => {
          setMainView(SECTION_VIEW[id] ?? "canvas");
          if (isElements) setModelTreeOpen(!modelTreeOpen);
        }}
        className={`flex h-8 items-center gap-2 rounded text-sm hover:bg-bg hover:text-text ${
          treeShown ? "w-8 justify-center" : "w-full px-2"
        } ${treeShown && active ? ACTIVE : "text-text-muted"} ${focusRing}`}
      >
        <Icon size={16} aria-hidden="true" className="shrink-0" />
        {!iconsOnly && <span className="truncate">{label}</span>}
      </button>,
    );
  };

  const quickBeam = withTooltip(
    "Quick Design: Beam",
    <button
      type="button"
      aria-label={iconsOnly ? "Quick Design: Beam" : undefined}
      aria-current={quickBeamActive ? "page" : undefined}
      onClick={() => setMainView("quickBeam")}
      className={`flex h-8 items-center gap-2 rounded text-sm hover:bg-bg hover:text-text ${
        treeShown ? "w-8 justify-center" : "w-full px-2"
      } ${quickBeamActive ? (treeShown ? ACTIVE : "bg-bg text-text") : "text-text-muted"} ${focusRing}`}
    >
      <Calculator size={16} aria-hidden="true" className="shrink-0" />
      {!iconsOnly && <span className="truncate">Beam</span>}
    </button>,
  );

  const collapseButton = (
    <IconButton
      icon={collapsed ? PanelLeftOpen : PanelLeftClose}
      label={collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"}
      aria-expanded={!collapsed}
      onClick={toggleSidebar}
    />
  );

  if (treeShown) {
    return (
      <nav
        id={navId}
        aria-label="Sidebar"
        data-collapsed={collapsed}
        data-tree-open="true"
        style={{ width: resize.width_px }}
        className="relative flex shrink-0 flex-col border-r border-border bg-surface text-text"
      >
        {handle}
        <ul aria-label="Sections" className="flex flex-wrap gap-0.5 p-1.5">
          {SIDEBAR_SECTIONS.map((section) => (
            <li key={section.id}>{sectionButton(section)}</li>
          ))}
          <li className="ml-1 border-l border-border pl-1">{quickBeam}</li>
          <li className="ml-auto">{collapseButton}</li>
        </ul>
        <div
          data-testid="model-tree-box"
          className="relative min-h-0 flex-1 overflow-auto border-t border-border p-1.5"
        >
          <ModelTree />
        </div>
      </nav>
    );
  }

  return (
    <nav
      id={navId}
      aria-label="Sidebar"
      data-collapsed={collapsed}
      style={collapsed ? undefined : { width: resize.width_px }}
      className={`relative flex shrink-0 flex-col border-r border-border bg-surface text-text ${collapsed ? "w-12" : ""}`}
    >
      {!collapsed && handle}
      <ul className="flex flex-1 flex-col gap-0.5 p-1.5">
        {SIDEBAR_SECTIONS.map((section) => (
          <li key={section.id}>{sectionButton(section)}</li>
        ))}
      </ul>
      <div className="border-t border-border p-1.5">
        {!collapsed && (
          <h3 className="px-2 pt-1 pb-0.5 text-xs font-semibold text-text-muted">Quick Design</h3>
        )}
        {quickBeam}
      </div>
      <div className="border-t border-border p-1.5">{collapseButton}</div>
    </nav>
  );
}
