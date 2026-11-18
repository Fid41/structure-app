import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { Tabs as RadixTabs } from "radix-ui";
import { useId } from "react";
import { IconButton } from "../../components/IconButton";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { focusRing } from "../../components/styles";
import { PropertiesPanel } from "../properties/PropertiesPanel";
import { QuickBeamCalc } from "../quick-beam/QuickBeamCalc";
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
];

/** Right-hand dock with the Properties and Calculations tabs (spec 10 step 2c): collapse,
 * resize and width persistence; the tab clicked is remembered. */
export function CalcPanelDock() {
  const open = useLayoutStore((state) => state.calcPanelOpen);
  const storedWidth_px = useLayoutStore((state) => state.calcPanelWidth_px);
  const toggle = useLayoutStore((state) => state.toggleCalcPanel);
  const setWidth = useLayoutStore((state) => state.setCalcPanelWidth);
  const tab = useLayoutStore((state) => state.dockTab);
  const chooseTab = useLayoutStore((state) => state.chooseDockTab);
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
        onValueChange={(value) => chooseTab(value === "calc" ? "calc" : "properties")}
        className="flex min-h-0 flex-1 flex-col"
      >
        <header className="flex h-9 items-end justify-between gap-2 border-b border-border px-3">
          <RadixTabs.List aria-label="Right panel" className="flex">
            {TABS.map((t) => (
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
          <QuickBeamCalc
            empty={<p className="text-text-muted">Select an element to see its calculations.</p>}
          />
        </RadixTabs.Content>
      </RadixTabs.Root>
    </aside>
  );
}
