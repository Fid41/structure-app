import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { Tabs as RadixTabs } from "radix-ui";
import { useId } from "react";
import { IconButton } from "../../components/IconButton";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { focusRing } from "../../components/styles";
import { PropertiesPanel } from "../properties/PropertiesPanel";
import { useProjectStore } from "../project/projectStore";
import { QuickBeamCalc } from "../quick-beam/QuickBeamCalc";
import { BeamDesignPanel } from "../results/BeamDesignPanel";
import { ColumnDesignPanel } from "../results/ColumnDesignPanel";
import { DrawingDockPanel } from "../drawings/DrawingDockPanel";
import { FoundationDesignPanel } from "../results/FoundationDesignPanel";
import { ElementTrace } from "../results/ElementTrace";
import { SlabDesignPanel } from "../results/SlabDesignPanel";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import {
  CALC_PANEL_MAX_WIDTH_PX,
  CALC_PANEL_MIN_WIDTH_PX,
  clampCalcPanelWidth,
  useLayoutStore,
  type DockTab,
} from "./layoutStore";

const TABS: { value: DockTab; label: string }[] = [
  { value: "properties", label: "Properties" },
  { value: "calc", label: "Calculations" },
  { value: "drawing", label: "Drawing" },
];

/** Right-hand dock with the Properties and Calculations tabs (spec 10 step 2c), and the
 * Drawing tab while the Drawings page is shown: collapse, resize and width persistence; the
 * tab clicked is remembered. */
export function CalcPanelDock() {
  const open = useLayoutStore((state) => state.calcPanelOpen);
  const storedWidth_px = useLayoutStore((state) => state.calcPanelWidth_px);
  const toggle = useLayoutStore((state) => state.toggleCalcPanel);
  const setWidth = useLayoutStore((state) => state.setCalcPanelWidth);
  const tab = useLayoutStore((state) => state.dockTab);
  const chooseTab = useLayoutStore((state) => state.chooseDockTab);
  const drawings = useLayoutStore((state) => state.mainView === "drawings");
  const tabs = TABS.filter((t) => t.value !== "drawing" || drawings);
  const panelId = useId();
  // The handle is on the left edge: moving left widens the panel.
  const resize = useResizableWidth({
    stored_px: storedWidth_px,
    min_px: CALC_PANEL_MIN_WIDTH_PX,
    max_px: CALC_PANEL_MAX_WIDTH_PX,
    edge: "left",
    clamp: clampCalcPanelWidth,
    onCommit: setWidth,
  });

  if (!open) {
    return (
      <aside
        aria-label="Calc panel"
        data-open="false"
        className="flex w-10 shrink-0 flex-col items-center border-l border-border bg-surface py-1.5"
      >
        <IconButton
          icon={PanelRightOpen}
          label="Expand calc panel (Ctrl+J)"
          aria-expanded={false}
          onClick={toggle}
        />
      </aside>
    );
  }

  const width_px = resize.width_px;

  return (
    <aside
      id={panelId}
      aria-label="Calc panel"
      data-open="true"
      style={{ width: width_px }}
      className="relative flex shrink-0 flex-col border-l border-border bg-surface text-text"
    >
      <ResizeHandle
        label="Resize calc panel"
        controls={panelId}
        min_px={CALC_PANEL_MIN_WIDTH_PX}
        max_px={CALC_PANEL_MAX_WIDTH_PX}
        edge="left"
        resize={resize}
      />
      <RadixTabs.Root
        value={tab}
        onValueChange={(value) =>
          chooseTab(value === "calc" || value === "drawing" ? value : "properties")
        }
        className="flex min-h-0 flex-1 flex-col"
      >
        <header className="flex h-9 items-end justify-between gap-2 border-b border-border px-3">
          <RadixTabs.List aria-label="Right panel" className="flex">
            {tabs.map((t) => (
              <RadixTabs.Trigger
                key={t.value}
                value={t.value}
                className={`-mb-px h-8 border-b-2 border-transparent px-3 text-sm font-semibold text-text-muted hover:text-text data-[state=active]:border-accent data-[state=active]:text-text ${focusRing}`}
              >
                {t.label}
              </RadixTabs.Trigger>
            ))}
          </RadixTabs.List>
          <IconButton
            icon={PanelRightClose}
            label="Collapse calc panel (Ctrl+J)"
            aria-expanded
            onClick={toggle}
            className="self-center"
          />
        </header>
        <RadixTabs.Content value="properties" className="min-h-0 flex-1 overflow-auto p-3 text-sm">
          <PropertiesPanel />
        </RadixTabs.Content>
        <RadixTabs.Content value="calc" className="min-h-0 flex-1 overflow-auto p-3 text-sm">
          <CalcContent />
        </RadixTabs.Content>
        {drawings && (
          <RadixTabs.Content value="drawing" className="min-h-0 flex-1 overflow-auto p-3 text-sm">
            <DrawingDockPanel />
          </RadixTabs.Content>
        )}
      </RadixTabs.Root>
    </aside>
  );
}

/** The Calculations tab: the selected project element's design (a designed beam, slab or column) or analysis
 * trace (one element selected, not in Quick Design), else the quick beam result. */
function CalcContent() {
  const projectOpen = useProjectStore((s) => s.opened !== null);
  const quickBeam = useLayoutStore((s) => s.mainView === "quickBeam");
  const only = useSelectionStore((s) => {
    const elements = selectedOfKind(s.selectedIds, "element");
    return elements.length === 1 ? (elements[0] ?? null) : null;
  });
  const designed = useProjectStore((s) => {
    const result = s.opened?.project.results.find((r) => r.element_id === only);
    return result?.data !== undefined && "design" in result.data;
  });
  const kind = useProjectStore((s) => s.opened?.project.elements.find((e) => e.id === only)?.kind);
  if (projectOpen && !quickBeam && only !== null) {
    if (!designed) return <ElementTrace elementId={only} />;
    if (kind === "slab") return <SlabDesignPanel elementId={only} />;
    if (kind === "column") return <ColumnDesignPanel elementId={only} />;
    if (kind === "foundation") return <FoundationDesignPanel elementId={only} />;
    return <BeamDesignPanel elementId={only} />;
  }
  return (
    <QuickBeamCalc
      empty={<p className="text-text-muted">Select an element to see its calculations.</p>}
    />
  );
}
