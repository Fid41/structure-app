import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { IconButton } from "../../components/IconButton";
import { focusRing } from "../../components/styles";
import { QuickBeamCalc } from "../quick-beam/QuickBeamCalc";
import {
  CALC_PANEL_MAX_WIDTH_PX,
  CALC_PANEL_MIN_WIDTH_PX,
  clampCalcPanelWidth,
  useLayoutStore,
} from "./layoutStore";

const KEYBOARD_STEP_PX = 16;

interface Drag {
  startX_px: number;
  startWidth_px: number;
  width_px: number;
}

/** Right-hand dock for the calc panel: collapse, resize and width persistence. */
export function CalcPanelDock() {
  const open = useLayoutStore((state) => state.calcPanelOpen);
  const storedWidth_px = useLayoutStore((state) => state.calcPanelWidth_px);
  const toggle = useLayoutStore((state) => state.toggleCalcPanel);
  const setWidth = useLayoutStore((state) => state.setCalcPanelWidth);
  const [drag, setDrag] = useState<Drag | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const dragging = drag !== null;
  const panelId = useId();

  function updateDrag(next: Drag | null): void {
    dragRef.current = next;
    setDrag(next);
  }

  // While dragging, track the pointer on the window and save the width once on release.
  useEffect(() => {
    if (!dragging) return;
    function onMove(event: globalThis.PointerEvent): void {
      const current = dragRef.current;
      if (!current) return;
      // The handle is on the left edge: moving left widens the panel.
      const width_px = clampCalcPanelWidth(
        current.startWidth_px + current.startX_px - event.clientX,
      );
      dragRef.current = { ...current, width_px };
      setDrag(dragRef.current);
    }
    function onUp(): void {
      const current = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (current) setWidth(current.width_px);
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [dragging, setWidth]);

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

  const width_px = drag ? drag.width_px : storedWidth_px;

  function onHandlePointerDown(event: PointerEvent<HTMLDivElement>): void {
    event.preventDefault();
    updateDrag({ startX_px: event.clientX, startWidth_px: width_px, width_px });
  }

  function onHandleKeyDown(event: KeyboardEvent<HTMLDivElement>): void {
    const next: Record<string, number> = {
      ArrowLeft: width_px + KEYBOARD_STEP_PX,
      ArrowRight: width_px - KEYBOARD_STEP_PX,
      Home: CALC_PANEL_MIN_WIDTH_PX,
      End: CALC_PANEL_MAX_WIDTH_PX,
    };
    const target = next[event.key];
    if (target === undefined) return;
    event.preventDefault();
    setWidth(target);
  }

  return (
    <aside
      id={panelId}
      aria-label="Calc panel"
      data-open="true"
      style={{ width: width_px }}
      className="relative flex shrink-0 flex-col border-l border-border bg-surface text-text"
    >
      <div
        role="separator"
        tabIndex={0}
        aria-label="Resize calc panel"
        aria-orientation="vertical"
        aria-controls={panelId}
        aria-valuemin={CALC_PANEL_MIN_WIDTH_PX}
        aria-valuemax={CALC_PANEL_MAX_WIDTH_PX}
        aria-valuenow={width_px}
        onPointerDown={onHandlePointerDown}
        onKeyDown={onHandleKeyDown}
        className={`absolute inset-y-0 -left-1 w-2 cursor-col-resize hover:bg-accent/30 ${drag ? "bg-accent/30" : ""} ${focusRing}`}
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
