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
import { IconButton } from "../../components/IconButton";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { ModelTree } from "../model-tree/ModelTree";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore, type MainView } from "./layoutStore";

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
 * shows the canvas and opens or closes the model tree below the sections (unit 3.5c). */
const SECTION_VIEW: Partial<Record<string, MainView>> = {
  project: "projectSetup",
  grids: "gridsStoreys",
};

export function Sidebar() {
  const collapsed = useLayoutStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const mainView = useLayoutStore((state) => state.mainView);
  const setMainView = useLayoutStore((state) => state.setMainView);
  const modelTreeOpen = useLayoutStore((state) => state.modelTreeOpen);
  const setModelTreeOpen = useLayoutStore((state) => state.setModelTreeOpen);
  const projectOpen = useProjectStore((state) => state.opened !== null);
  const treeShown = !collapsed && modelTreeOpen && projectOpen;
  const quickBeamActive = mainView === "quickBeam";
  const quickBeam = (
    <button
      type="button"
      aria-label={collapsed ? "Quick Design: Beam" : undefined}
      aria-current={quickBeamActive ? "page" : undefined}
      onClick={() => setMainView("quickBeam")}
      className={`flex h-8 w-full items-center gap-2 rounded px-2 text-sm hover:bg-bg hover:text-text ${quickBeamActive ? "bg-bg text-text" : "text-text-muted"} ${focusRing}`}
    >
      <Calculator size={16} aria-hidden="true" className="shrink-0" />
      {!collapsed && <span className="truncate">Beam</span>}
    </button>
  );

  return (
    <nav
      aria-label="Sidebar"
      data-collapsed={collapsed}
      className={`flex shrink-0 flex-col border-r border-border bg-surface text-text ${collapsed ? "w-12" : treeShown ? "w-64" : "w-52"}`}
    >
      <ul className={`flex flex-col gap-0.5 p-1.5 ${treeShown ? "" : "flex-1"}`}>
        {SIDEBAR_SECTIONS.map(({ id, label, icon: Icon }) => {
          const item = (
            <button
              type="button"
              aria-label={collapsed ? label : undefined}
              aria-current={SECTION_VIEW[id] === mainView ? "page" : undefined}
              aria-expanded={id === "elements" && projectOpen ? modelTreeOpen : undefined}
              onClick={() => {
                setMainView(SECTION_VIEW[id] ?? "canvas");
                if (id === "elements") setModelTreeOpen(!modelTreeOpen);
              }}
              className={`flex h-8 w-full items-center gap-2 rounded px-2 text-sm text-text-muted hover:bg-bg hover:text-text ${focusRing}`}
            >
              <Icon size={16} aria-hidden="true" className="shrink-0" />
              {!collapsed && <span className="truncate">{label}</span>}
            </button>
          );
          return <li key={id}>{collapsed ? <Tooltip content={label}>{item}</Tooltip> : item}</li>;
        })}
      </ul>
      {treeShown && (
        <div className="min-h-0 flex-1 overflow-auto border-t border-border p-1.5">
          <ModelTree />
        </div>
      )}
      <div className="border-t border-border p-1.5">
        {!collapsed && (
          <h3 className="px-2 pt-1 pb-0.5 text-xs font-semibold text-text-muted">Quick Design</h3>
        )}
        {collapsed ? <Tooltip content="Quick Design: Beam">{quickBeam}</Tooltip> : quickBeam}
      </div>
      <div className="border-t border-border p-1.5">
        <IconButton
          icon={collapsed ? PanelLeftOpen : PanelLeftClose}
          label={collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"}
          aria-expanded={!collapsed}
          onClick={toggleSidebar}
        />
      </div>
    </nav>
  );
}
