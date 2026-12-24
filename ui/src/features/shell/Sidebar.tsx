import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useId } from "react";
import { IconButton } from "../../components/IconButton";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { ModelTree } from "../model-tree/ModelTree";
import { useProjectStore } from "../project/projectStore";
import {
  SIDEBAR_MAX_WIDTH_PX,
  SIDEBAR_MIN_WIDTH_PX,
  clampSidebarWidth,
  useLayoutStore,
} from "./layoutStore";

/** The left sidebar is the model explorer only (ui-context.md §3); the pages are tabs in the
 * tab bar. It collapses to a thin rail (Ctrl+B) and keeps its width in `ui.layout`. */
export function Sidebar() {
  const collapsed = useLayoutStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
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

  const collapseButton = (
    <IconButton
      icon={collapsed ? PanelLeftOpen : PanelLeftClose}
      label={collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"}
      aria-expanded={!collapsed}
      onClick={toggleSidebar}
    />
  );

  if (collapsed) {
    return (
      <nav
        id={navId}
        aria-label="Sidebar"
        data-collapsed="true"
        data-sidebar
        className="flex w-10 shrink-0 flex-col items-center border-r border-border bg-surface p-1 text-text"
      >
        {collapseButton}
      </nav>
    );
  }

  return (
    <nav
      id={navId}
      aria-label="Sidebar"
      data-collapsed="false"
      data-sidebar
      style={{ width: resize.width_px }}
      className="relative flex shrink-0 flex-col border-r border-border bg-surface text-text"
    >
      <ResizeHandle
        label="Resize sidebar"
        controls={navId}
        min_px={SIDEBAR_MIN_WIDTH_PX}
        max_px={SIDEBAR_MAX_WIDTH_PX}
        edge="right"
        resize={resize}
      />
      <div data-testid="model-tree-box" className="relative min-h-0 flex-1 overflow-auto p-1.5">
        {projectOpen ? (
          <ModelTree headerActions={collapseButton} />
        ) : (
          <div className="flex items-center justify-between pl-1">
            <p className="text-xs text-text-muted">No project open</p>
            {collapseButton}
          </div>
        )}
      </div>
    </nav>
  );
}
