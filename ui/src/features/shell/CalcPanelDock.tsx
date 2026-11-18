import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { useId } from "react";
import { IconButton } from "../../components/IconButton";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { QuickBeamCalc } from "../quick-beam/QuickBeamCalc";
import {
  CALC_PANEL_MAX_WIDTH_PX,
  CALC_PANEL_MIN_WIDTH_PX,
  clampCalcPanelWidth,
  useLayoutStore,
} from "./layoutStore";

/** Right-hand dock for the calc panel: collapse, resize and width persistence. */
export function CalcPanelDock() {
  const open = useLayoutStore((state) => state.calcPanelOpen);
  const storedWidth_px = useLayoutStore((state) => state.calcPanelWidth_px);
  const toggle = useLayoutStore((state) => state.toggleCalcPanel);
  const setWidth = useLayoutStore((state) => state.setCalcPanelWidth);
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
      <header className="flex h-9 items-center justify-between gap-2 border-b border-border px-3">
        <h2 className="text-sm font-semibold">Calculations</h2>
        <IconButton
          icon={PanelRightClose}
          label="Collapse calc panel (Ctrl+J)"
          aria-expanded
          onClick={toggle}
        />
      </header>
      <div className="min-h-0 flex-1 overflow-auto p-3 text-sm">
        <QuickBeamCalc
          empty={<p className="text-text-muted">Select an element to see its calculations.</p>}
        />
      </div>
    </aside>
  );
}
