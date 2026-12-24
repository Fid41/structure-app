// The ribbon under the tab row (unit 3.5g-2, Revit/AutoCAD style): the active tab's
// commands in labelled groups. While the row is too narrow, groups from the right switch to
// small icons with tooltips; they are never folded into a dropdown list (spec 28, founder).
// If even that does not fit (below 1366 px) the row scrolls. The tab is the chosen ribbon
// tab (File, or Home for Quick Design, while no project is open); hidden while minimised
// (double-click a tab).
import { ChevronUp } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "../../components/IconButton";
import { useElementSize } from "../canvas/useElementSize";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore } from "../shell/layoutStore";
import { useEditorStore, type Tool } from "../editor/editorStore";
import { MEMBER_TABS, RIBBON_TABS, type RibbonTabDef, type RibbonTabId } from "../shell/tabs";
import { useFontsVersion } from "../shell/useFontsVersion";
import { RibbonButton, type RibbonCommand } from "./RibbonButton";
import { useRibbonGroups } from "./ribbonTabs";

export interface RibbonGroup {
  id: string;
  label: string;
  commands: RibbonCommand[];
  /** Controls instead of commands (the tool options). */
  content?: ReactNode;
  /** Kept (for the tool options' history); no group folds into a dropdown any more. */
  noMenu?: boolean;
}

type GroupMode = "large" | "small";

/** The mode of every group at a fitting level: groups from the right turn small (icons with
 * tooltips), one per level. */
export function groupModes(groups: readonly RibbonGroup[], level: number): GroupMode[] {
  return groups.map((_, index) => (index >= groups.length - level ? "small" : "large"));
}

export function ribbonLevels(groups: readonly RibbonGroup[]): number {
  return groups.length;
}

/** The member tab of each placement tool. */
const TOOL_TAB: Partial<Record<Tool, RibbonTabId>> = {
  column: "columns",
  beam: "beams",
  slab: "slabs",
  wall: "walls",
  foundation: "foundations",
};

/** Picking a tool (key or button) shows its member tab, where its options are (spec 28),
 * only from Home or a member tab (the contextual-tab rule, founder). */
function useToolTab(): void {
  const tool = useEditorStore((s) => s.tool);
  useEffect(() => {
    const target = TOOL_TAB[tool];
    const { ribbonTab, setRibbonTab } = useLayoutStore.getState();
    if (target && (ribbonTab === "home" || MEMBER_TABS.includes(ribbonTab))) setRibbonTab(target);
  }, [tool]);
}

export function Ribbon() {
  useToolTab();
  const minimised = useLayoutStore((s) => s.ribbonMinimised);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const ribbonTab = useLayoutStore((s) => s.ribbonTab);
  const shown = projectOpen ? ribbonTab : ribbonTab === "home" ? "home" : "file";
  const tab = RIBBON_TABS.find((t) => t.id === shown);
  if (tab === undefined || minimised) return null;
  return <RibbonStrip tab={tab} />;
}

function RibbonStrip({ tab }: { tab: RibbonTabDef }) {
  const groups = useRibbonGroups(tab.id);
  const toggleRibbon = useLayoutStore((s) => s.toggleRibbon);
  const rowRef = useRef<HTMLDivElement>(null);
  const size = useElementSize(rowRef);
  // The level found for one row width and set of groups; anything else starts again.
  const fonts = useFontsVersion(); // a cold start may measure with the fallback font
  const shape = `${tab.id}|${groups.map((g) => g.id).join(",")}|${size.width}|${fonts}`;
  const [fit, setFit] = useState({ shape: "", level: 0 });
  const level = fit.shape === shape ? fit.level : 0;
  const max = ribbonLevels(groups);

  useLayoutEffect(() => {
    const row = rowRef.current;
    if (row === null) return;
    const overflowing = row.scrollWidth > row.clientWidth && level < max;
    if (overflowing || fit.shape !== shape) {
      setFit({ shape, level: overflowing ? level + 1 : level });
    }
  }, [shape, level, max, fit.shape]);

  const modes = groupModes(groups, level);
  return (
    <div className="flex items-stretch border-b border-border bg-surface text-text">
      <div
        ref={rowRef}
        role="toolbar"
        aria-label={`${tab.label} tools`}
        data-testid="ribbon"
        data-fit-level={level}
        className="flex min-w-0 flex-1 items-stretch overflow-x-auto px-1"
      >
        {groups.map((group, index) => (
          <Group key={group.id} group={group} mode={modes[index] ?? "large"} />
        ))}
      </div>
      <div className="flex items-start p-1">
        <IconButton
          icon={ChevronUp}
          label="Minimise the ribbon (double-click a tab)"
          onClick={toggleRibbon}
        />
      </div>
    </div>
  );
}

function Group({ group, mode }: { group: RibbonGroup; mode: GroupMode }) {
  const small = mode === "small";
  return (
    <div
      role="group"
      aria-label={group.label}
      data-mode={mode}
      className="flex shrink-0 flex-col justify-between border-r border-border px-1.5 pt-1"
    >
      <div className={`flex h-16 items-center gap-0.5 ${small ? "flex-wrap content-center" : ""}`}>
        {group.commands.map((command) => (
          <RibbonButton key={command.id} command={command} small={small} />
        ))}
        {group.content}
      </div>
      <div className="whitespace-nowrap pb-0.5 text-center text-[11px] text-text-muted">
        {group.label}
      </div>
    </div>
  );
}
