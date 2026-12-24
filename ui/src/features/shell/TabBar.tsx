// The ribbon tabs under the top bar (spec 28, Figma 21d): File | Home | Grid & Storeys |
// Columns | Beams | Slabs | Walls | Foundations | Loads | Analysis | Design | Detailing |
// Reports, then Quick Design: Beam; the storey picker and the model actions sit on the right.
// A tab chooses the ribbon; the tabs whose tools work on the plan also show it. When the row is too narrow, first the actions collapse
// to icons with tooltips, then tabs from the end move into a "More" menu: the row never
// scrolls or overflows.
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Calculator,
  ChevronDown,
  DraftingCompass,
  FileDown,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useCallback, useId, useLayoutEffect, useRef, useState } from "react";
import { Button, type ButtonVariant } from "../../components/Button";
import { Select } from "../../components/Select";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { useElementSize } from "../canvas/useElementSize";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { useAnalyseActions, type AnalyseAction } from "../analysis/useAnalyseActions";
import { useValidationStore } from "../validation/validationStore";
import { useFontsVersion } from "./useFontsVersion";
import { useLayoutStore } from "./layoutStore";
import { NO_PROJECT_REASON, RIBBON_TABS, ribbonTabEnabled, type RibbonTabDef } from "./tabs";

export const PDF_REASON = "Run a design first";
export const CHECK_RUNNING_REASON = "The model check is running";
const QUICK_BEAM = "Quick Design: Beam";

/** Fitting level: 0 full, 1 action icons, 1 + n icons and the last n tabs under More. */
export function fitOf(level: number): { iconActions: boolean; overflowCount: number } {
  return { iconActions: level >= 1, overflowCount: Math.max(0, level - 1) };
}
const MAX_LEVEL = 1 + RIBBON_TABS.length;

export function TabBar() {
  const mainView = useLayoutStore((s) => s.mainView);
  const setMainView = useLayoutStore((s) => s.setMainView);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const rowRef = useRef<HTMLDivElement>(null);
  const size = useElementSize(rowRef);
  // The level found for one row width; a new width starts again from the full row.
  // The level found for one row width and font state; anything else starts again.
  const fonts = useFontsVersion();
  const key = `${size.width}|${fonts}`;
  const [fit, setFit] = useState({ key: "", level: 0 });
  const level = fit.key === key ? fit.level : 0;

  // Step down one level per render until the row fits (measured, so a layout effect).
  useLayoutEffect(() => {
    const row = rowRef.current;
    if (row === null) return;
    const overflowing = row.scrollWidth > row.clientWidth && level < MAX_LEVEL;
    if (overflowing || fit.key !== key) {
      setFit({ key, level: overflowing ? level + 1 : level });
    }
  }, [key, level, fit.key]);

  const { iconActions, overflowCount } = fitOf(level);
  const shown = RIBBON_TABS.slice(0, RIBBON_TABS.length - overflowCount);
  const overflow = RIBBON_TABS.slice(RIBBON_TABS.length - overflowCount);
  const ribbonTab = useLayoutStore((s) => s.ribbonTab);
  const quickActive = mainView === "quickBeam";
  // Without a project only File works: its ribbon holds New and Open.
  const active = quickActive ? null : projectOpen ? ribbonTab : "file";
  const open = useCallback(
    (tab: RibbonTabDef) => {
      useLayoutStore.getState().setRibbonTab(tab.id);
      // The plan tabs show the plan; the others keep the page, except Quick Design, which
      // has no ribbon (the plan, or the Start screen without a project, is shown instead).
      const inQuick = useLayoutStore.getState().mainView === "quickBeam";
      const view = tab.view ?? (inQuick ? "canvas" : null);
      if (view !== null && (projectOpen || view === "canvas")) setMainView(view);
    },
    [setMainView, projectOpen],
  );

  return (
    <div
      ref={rowRef}
      data-testid="tab-bar"
      data-fit-level={level}
      className="flex items-center gap-2 overflow-hidden border-b border-border bg-surface px-2 text-text"
    >
      <div role="tablist" aria-label="Ribbon tabs" className="flex shrink-0 items-stretch">
        {shown.map((tab) => (
          <TabButton
            key={tab.id}
            tab={tab}
            active={active === tab.id}
            enabled={ribbonTabEnabled(tab.id, projectOpen)}
            onOpen={open}
          />
        ))}
      </div>
      {overflow.length > 0 && (
        <MoreMenu tabs={overflow} active={active} projectOpen={projectOpen} onOpen={open} />
      )}
      <button
        type="button"
        aria-current={quickActive ? "page" : undefined}
        onClick={() => setMainView("quickBeam")}
        className={`flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 border-l border-l-border px-3 text-sm hover:text-text ${
          quickActive ? "border-b-accent text-text" : "border-b-transparent text-text-muted"
        } ${focusRing}`}
      >
        <Calculator size={14} aria-hidden="true" />
        {QUICK_BEAM}
      </button>
      <div className="ml-auto flex shrink-0 items-center gap-2 py-1">
        <StoreyPicker />
        <ModelActions iconOnly={iconActions} />
      </div>
    </div>
  );
}

interface TabButtonProps {
  tab: RibbonTabDef;
  active: boolean;
  enabled: boolean;
  onOpen: (tab: RibbonTabDef) => void;
}

function TabButton({ tab, active, enabled, onOpen }: TabButtonProps) {
  const Icon = tab.icon;
  const file = tab.id === "file";
  const button = (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      aria-disabled={!enabled || undefined}
      onClick={() => enabled && onOpen(tab)}
      onDoubleClick={() => enabled && useLayoutStore.getState().toggleRibbon()}
      className={`flex h-9 items-center gap-1.5 whitespace-nowrap border-b-2 px-3 text-sm ${
        file
          ? `mr-1 rounded-t-sm bg-brand-primary font-medium text-text-inverse ${
              active ? "border-text-inverse" : "border-transparent hover:opacity-90"
            }`
          : active
            ? "border-brand-primary font-medium text-text-primary"
            : "border-transparent text-text-secondary hover:text-text-primary"
      } ${enabled ? "" : "cursor-not-allowed opacity-60 hover:text-text-secondary"} ${focusRing}`}
    >
      {!file && <Icon size={14} aria-hidden="true" />}
      {tab.label}
    </button>
  );
  return enabled ? button : <Tooltip content={NO_PROJECT_REASON}>{button}</Tooltip>;
}

interface MoreMenuProps {
  tabs: readonly RibbonTabDef[];
  active: string | null;
  projectOpen: boolean;
  onOpen: (tab: RibbonTabDef) => void;
}

function MoreMenu({ tabs, active, projectOpen, onOpen }: MoreMenuProps) {
  const hasActive = tabs.some((tab) => tab.id === active);
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className={`flex h-9 shrink-0 items-center gap-1 whitespace-nowrap border-b-2 px-3 text-sm ${
            hasActive ? "border-accent text-text" : "border-transparent text-text-muted"
          } hover:text-text ${focusRing}`}
        >
          More
          <ChevronDown size={14} aria-hidden="true" />
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={2}
          className="z-50 min-w-40 rounded border border-border bg-surface p-1 font-sans text-sm text-text shadow"
        >
          {tabs.map((tab) => {
            const Icon = tab.icon;
            return (
              <DropdownMenu.Item
                key={tab.id}
                disabled={!ribbonTabEnabled(tab.id, projectOpen)}
                onSelect={() => onOpen(tab)}
                className={`flex cursor-default items-center gap-2 rounded px-2 py-1 outline-none data-[disabled]:text-text-muted data-[highlighted]:bg-bg ${
                  tab.id === active ? "text-brand-text" : ""
                }`}
              >
                <Icon size={14} aria-hidden="true" />
                <span className="flex-1">{tab.label}</span>
              </DropdownMenu.Item>
            );
          })}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Analyse / Re-run out-of-date: live when the engine's gate allows, else why not. */
function RunAction({
  label,
  icon: Icon,
  iconOnly,
  action,
  projectOpen,
  variant = "secondary",
}: {
  label: string;
  icon: LucideIcon;
  iconOnly: boolean;
  action: AnalyseAction;
  projectOpen: boolean;
  variant?: ButtonVariant;
}) {
  if (!projectOpen || action.reason !== null)
    return (
      <DisabledAction
        label={label}
        icon={Icon}
        iconOnly={iconOnly}
        reason={projectOpen ? (action.reason ?? "") : NO_PROJECT_REASON}
        variant={variant}
      />
    );
  return (
    <Tooltip content={action.hint}>
      <Button
        variant={variant}
        aria-label={iconOnly ? label : undefined}
        onClick={action.run}
        className={`whitespace-nowrap ${iconOnly ? "px-2" : ""}`}
      >
        {iconOnly ? <Icon size={16} aria-hidden="true" /> : label}
      </Button>
    </Tooltip>
  );
}

function ModelActions({ iconOnly }: { iconOnly: boolean }) {
  const canExport = useQuickBeamStore((s) => s.result !== null && s.resultRequest !== null);
  const openExport = useQuickBeamStore((s) => s.setExportOpen);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const running = useValidationStore((s) => s.running);
  const actions = useAnalyseActions();
  const validate = () => {
    useLayoutStore.getState().openDrawer("check");
    void useValidationStore.getState().validate();
  };
  return (
    <div className="flex items-center gap-2" role="toolbar" aria-label="Model actions">
      {projectOpen && !running ? (
        <Tooltip content="Check the model for problems (Model check)">
          <Button
            variant="secondary"
            aria-label={iconOnly ? "Validate" : undefined}
            onClick={validate}
            className={`whitespace-nowrap ${iconOnly ? "px-2" : ""}`}
          >
            {iconOnly ? <ShieldCheck size={16} aria-hidden="true" /> : "Validate"}
          </Button>
        </Tooltip>
      ) : (
        <DisabledAction
          label="Validate"
          icon={ShieldCheck}
          iconOnly={iconOnly}
          reason={projectOpen ? CHECK_RUNNING_REASON : NO_PROJECT_REASON}
          variant="secondary"
        />
      )}
      <RunAction
        label="Analyse"
        icon={Activity}
        iconOnly={iconOnly}
        action={actions.analyse}
        projectOpen={projectOpen}
      />
      <RunAction
        label="Re-run out-of-date"
        icon={RefreshCw}
        iconOnly={iconOnly}
        action={actions.rerun}
        projectOpen={projectOpen}
      />
      <RunAction
        label="Design"
        icon={DraftingCompass}
        iconOnly={iconOnly}
        action={actions.design}
        projectOpen={projectOpen}
        variant="primary"
      />
      {canExport ? (
        // Single element (the shown quick beam); multi-element reports are spec 24.
        <Tooltip content="Export the calc sheet of the shown result">
          <Button
            variant="secondary"
            aria-label={iconOnly ? "PDF" : undefined}
            onClick={() => openExport(true)}
          >
            {iconOnly ? <FileDown size={16} aria-hidden="true" /> : "PDF"}
          </Button>
        </Tooltip>
      ) : (
        <DisabledAction
          label="PDF"
          icon={FileDown}
          iconOnly={iconOnly}
          reason={PDF_REASON}
          variant="secondary"
        />
      )}
    </div>
  );
}

interface DisabledActionProps {
  label: string;
  icon: LucideIcon;
  iconOnly: boolean;
  reason: string;
  variant: ButtonVariant;
}

/** A disabled action with its reason as a tooltip and as the button's description. A
 * disabled button gets no pointer or focus events, so the focusable wrapper is the trigger.
 * As an icon the tooltip also names the action. */
function DisabledAction({ label, icon: Icon, iconOnly, reason, variant }: DisabledActionProps) {
  const reasonId = useId();
  return (
    <Tooltip content={iconOnly ? `${label}: ${reason}` : reason}>
      <span tabIndex={0} className={`inline-flex shrink-0 cursor-not-allowed rounded ${focusRing}`}>
        <Button
          variant={variant}
          disabled
          aria-label={iconOnly ? label : undefined}
          aria-describedby={reasonId}
          className={`pointer-events-none whitespace-nowrap ${iconOnly ? "px-2" : ""}`}
        >
          {iconOnly ? <Icon size={16} aria-hidden="true" /> : label}
        </Button>
        <span id={reasonId} className="sr-only">
          {reason}
        </span>
      </span>
    </Tooltip>
  );
}

/** The storey shown on the plan, listed top-down as in the storey table. */
function StoreyPicker() {
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? null);
  const current = useEditorStore((s) => s.currentStoreyId);
  const setCurrent = useEditorStore((s) => s.setCurrentStorey);
  if (!storeys || storeys.length === 0) {
    return (
      <Select
        label="Storey"
        hideLabel
        options={[{ value: "", label: "No storeys" }]}
        disabled
        className="w-40"
      />
    );
  }
  const options = [...storeys]
    .reverse()
    .map((s) => ({ value: s.id, label: `${s.name} (${s.level_text})` }));
  return (
    <Select
      label="Storey"
      hideLabel
      options={options}
      value={shownStoreyId(current, storeys) ?? ""}
      onChange={(event) => setCurrent(event.target.value)}
      className="w-40"
    />
  );
}
