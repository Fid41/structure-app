// The ribbon tabs under the top bar (spec 28, Figma 21d): File | Home | Grid & Storeys |
// Columns | Beams | Slabs | Walls | Foundations | Loads | Analysis | Design | Detailing |
// Reports, all always shown (founder: no overflow menu). Tabs are text only with tight
// padding so the row fits from 1366 px; below that it scrolls with arrow buttons. A tab
// chooses the ribbon; the tabs whose tools work on the plan also show it.
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { useElementSize } from "../canvas/useElementSize";
import { useProjectStore } from "../project/projectStore";
import { useFontsVersion } from "./useFontsVersion";
import { useLayoutStore } from "./layoutStore";
import { NO_PROJECT_REASON, RIBBON_TABS, ribbonTabEnabled, type RibbonTabDef } from "./tabs";

/** How far one arrow click scrolls the row. */
const SCROLL_STEP_px = 200;

export function TabBar() {
  const setMainView = useLayoutStore((s) => s.setMainView);
  const ribbonTab = useLayoutStore((s) => s.ribbonTab);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const rowRef = useRef<HTMLDivElement>(null);
  const size = useElementSize(rowRef);
  const fonts = useFontsVersion();
  const [edges, setEdges] = useState({ left: false, right: false });

  // The arrows show only while the row is wider than its box (below 1366 px).
  const measure = useCallback(() => {
    const row = rowRef.current;
    if (row === null) return;
    const left = row.scrollLeft > 0;
    const right = row.scrollLeft + row.clientWidth < row.scrollWidth;
    setEdges((e) => (e.left === left && e.right === right ? e : { left, right }));
  }, []);
  useLayoutEffect(measure, [measure, size.width, fonts, projectOpen]);

  // Without a project only File and Home (Quick Design) work; File is shown.
  const active = projectOpen ? ribbonTab : ribbonTab === "home" ? "home" : "file";
  const open = useCallback(
    (tab: RibbonTabDef) => {
      useLayoutStore.getState().setRibbonTab(tab.id);
      // The plan tabs show the plan; the others keep the page (Quick Design included).
      if (tab.view !== null && projectOpen) setMainView(tab.view);
    },
    [setMainView, projectOpen],
  );
  const scroll = (by: number) => {
    rowRef.current?.scrollBy({ left: by });
    requestAnimationFrame(measure);
  };

  return (
    <div
      data-testid="tab-bar"
      className="flex items-stretch border-b border-border bg-surface text-text"
    >
      {edges.left && <Arrow label="Scroll tabs left" onClick={() => scroll(-SCROLL_STEP_px)} />}
      <div
        ref={rowRef}
        role="tablist"
        aria-label="Ribbon tabs"
        onScroll={measure}
        className="flex min-w-0 flex-1 items-stretch overflow-x-hidden px-1"
      >
        {RIBBON_TABS.map((tab) => (
          <TabButton
            key={tab.id}
            tab={tab}
            active={active === tab.id}
            enabled={ribbonTabEnabled(tab.id, projectOpen)}
            onOpen={open}
          />
        ))}
      </div>
      {edges.right && <Arrow label="Scroll tabs right" onClick={() => scroll(SCROLL_STEP_px)} />}
    </div>
  );
}

function Arrow({ label, onClick }: { label: string; onClick: () => void }) {
  const Icon = label.endsWith("left") ? ChevronLeft : ChevronRight;
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className={`flex w-7 shrink-0 items-center justify-center text-text-muted hover:text-text ${focusRing}`}
    >
      <Icon size={16} aria-hidden="true" />
    </button>
  );
}

interface TabButtonProps {
  tab: RibbonTabDef;
  active: boolean;
  enabled: boolean;
  onOpen: (tab: RibbonTabDef) => void;
}

function TabButton({ tab, active, enabled, onOpen }: TabButtonProps) {
  const file = tab.id === "file";
  const button = (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      aria-disabled={!enabled || undefined}
      onClick={() => enabled && onOpen(tab)}
      onDoubleClick={() => enabled && useLayoutStore.getState().toggleRibbon()}
      className={`flex h-9 shrink-0 items-center whitespace-nowrap border-b-2 px-2.5 text-sm ${
        file
          ? `mr-1 rounded-t-sm bg-brand-primary font-medium text-text-inverse ${
              active ? "border-text-inverse" : "border-transparent hover:opacity-90"
            }`
          : active
            ? "border-brand-primary font-medium text-text-primary"
            : "border-transparent text-text-secondary hover:text-text-primary"
      } ${enabled ? "" : "cursor-not-allowed opacity-60 hover:text-text-secondary"} ${focusRing}`}
    >
      {tab.label}
    </button>
  );
  return enabled ? button : <Tooltip content={NO_PROJECT_REASON}>{button}</Tooltip>;
}
