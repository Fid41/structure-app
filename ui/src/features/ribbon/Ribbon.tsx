// The ribbon under the tab row (unit 3.5g-2, Revit/AutoCAD style): the active tab's
// commands in labelled groups. It never overflows: while the row is too narrow, groups from
// the right first switch to small icons, then turn into one dropdown button each (a group
// marked `noMenu`, the tool options, never does). The tab is the chosen ribbon tab (spec 28;
// File while no project is open); hidden in Quick Design and while minimised (double-click a
// tab).
import { ChevronDown, ChevronUp } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "../../components/IconButton";
import { focusRing } from "../../components/styles";
import { useElementSize } from "../canvas/useElementSize";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore } from "../shell/layoutStore";
import { useEditorStore, type Tool } from "../editor/editorStore";
import { MEMBER_TABS, RIBBON_TABS, type RibbonTabDef, type RibbonTabId } from "../shell/tabs";
import { useFontsVersion } from "../shell/useFontsVersion";
import { RibbonButton, tooltipText, type RibbonCommand } from "./RibbonButton";
import { useRibbonGroups } from "./ribbonTabs";

export interface RibbonGroup {
  id: string;
  label: string;
  commands: RibbonCommand[];
  /** Controls instead of commands (the tool options). */
  content?: ReactNode;
  /** Never folded into a dropdown. */
  noMenu?: boolean;
}

type GroupMode = "large" | "small" | "menu";

/** The mode of every group at a fitting level: groups from the right turn small, one per
 * level, then (those allowed) into dropdowns. */
export function groupModes(groups: readonly RibbonGroup[], level: number): GroupMode[] {
  const modes: GroupMode[] = groups.map(() => "large");
  const steps: [number, GroupMode][] = [];
  for (let i = groups.length - 1; i >= 0; i--) steps.push([i, "small"]);
  for (let i = groups.length - 1; i >= 0; i--) {
    const g = groups[i];
    if (g && !g.noMenu && !g.content && g.commands.length > 0) steps.push([i, "menu"]);
  }
  for (const [index, mode] of steps.slice(0, level)) modes[index] = mode;
  return modes;
}

export function ribbonLevels(groups: readonly RibbonGroup[]): number {
  return (
    groups.length + groups.filter((g) => !g.noMenu && !g.content && g.commands.length > 0).length
  );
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
  const mainView = useLayoutStore((s) => s.mainView);
  const minimised = useLayoutStore((s) => s.ribbonMinimised);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const ribbonTab = useLayoutStore((s) => s.ribbonTab);
  const tab = RIBBON_TABS.find((t) => t.id === (projectOpen ? ribbonTab : "file"));
  if (tab === undefined || minimised || mainView === "quickBeam") return null;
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
        className="flex min-w-0 flex-1 items-stretch overflow-hidden px-1"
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
        {mode === "menu" ? (
          <GroupMenu group={group} />
        ) : (
          <>
            {group.commands.map((command) => (
              <RibbonButton key={command.id} command={command} small={small} />
            ))}
            {group.content}
          </>
        )}
      </div>
      <div className="whitespace-nowrap pb-0.5 text-center text-[11px] text-text-muted">
        {group.label}
      </div>
    </div>
  );
}

/** A group folded into one button; its commands become menu items. */
function GroupMenu({ group }: { group: RibbonGroup }) {
  const Icon = group.commands[0]?.icon;
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className={`inline-flex h-16 min-w-14 flex-col items-center justify-center gap-1 rounded px-1.5 text-text hover:bg-bg ${focusRing}`}
        >
          {Icon && <Icon size={22} aria-hidden="true" />}
          <span className="flex items-center whitespace-nowrap text-xs">
            {group.label}
            <ChevronDown size={12} aria-hidden="true" />
          </span>
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={2}
          className="z-50 min-w-48 rounded border border-border bg-surface p-1 font-sans text-sm text-text shadow"
        >
          {group.commands.map((command) => {
            const CommandIcon = command.icon;
            return (
              <DropdownMenu.Item
                key={command.id}
                disabled={Boolean(command.disabledReason)}
                title={tooltipText(command)}
                onSelect={command.run}
                className="flex cursor-default items-center gap-2 rounded px-2 py-1 outline-none data-[disabled]:text-text-muted data-[highlighted]:bg-bg"
              >
                <CommandIcon size={14} aria-hidden="true" />
                <span className="flex-1">{command.label}</span>
                {command.keys && (
                  <span className="font-mono text-xs text-text-muted">{command.keys}</span>
                )}
              </DropdownMenu.Item>
            );
          })}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
