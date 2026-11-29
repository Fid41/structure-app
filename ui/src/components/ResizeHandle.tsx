// A vertical resize handle on a panel edge, shared by the calc panel and the sidebar: drag
// with the pointer (live width, saved once on release) or use the keyboard (← → 16 px,
// Home = minimum, End = maximum). The handle is a focusable `separator` with aria-value*.
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { focusRing } from "./styles";

export const RESIZE_KEYBOARD_STEP_PX = 16;

interface Drag {
  startX_px: number;
  startWidth_px: number;
  width_px: number;
}

export interface ResizableWidth {
  /** The width to show: the live drag width while dragging, else the stored one. */
  width_px: number;
  dragging: boolean;
  onPointerDown: (event: PointerEvent<HTMLDivElement>) => void;
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void;
}

/**
 * `edge` is the side of the panel the handle sits on: "left" (calc panel: moving left
 * widens) or "right" (sidebar: moving right widens). `clamp` keeps a width in range;
 * `onCommit` saves the final width.
 */
export function useResizableWidth(options: {
  stored_px: number;
  min_px: number;
  max_px: number;
  edge: "left" | "right";
  clamp: (width_px: number) => number;
  onCommit: (width_px: number) => void;
}): ResizableWidth {
  const { stored_px, min_px, max_px, edge, clamp, onCommit } = options;
  const [drag, setDrag] = useState<Drag | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const dragging = drag !== null;
  const sign = edge === "left" ? -1 : 1;

  // While dragging, track the pointer on the window and save the width once on release.
  useEffect(() => {
    if (!dragging) return;
    function onMove(event: globalThis.PointerEvent): void {
      const current = dragRef.current;
      if (!current) return;
      const width_px = clamp(current.startWidth_px + sign * (event.clientX - current.startX_px));
      dragRef.current = { ...current, width_px };
      setDrag(dragRef.current);
    }
    function onUp(): void {
      const current = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (current) onCommit(current.width_px);
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [dragging, clamp, onCommit, sign]);

  const width_px = drag ? drag.width_px : stored_px;
  return {
    width_px,
    dragging,
    onPointerDown: (event) => {
      event.preventDefault();
      const next = { startX_px: event.clientX, startWidth_px: width_px, width_px };
      dragRef.current = next;
      setDrag(next);
    },
    onKeyDown: (event) => {
      const wider = width_px + RESIZE_KEYBOARD_STEP_PX;
      const narrower = width_px - RESIZE_KEYBOARD_STEP_PX;
      const next: Record<string, number> = {
        ArrowLeft: edge === "left" ? wider : narrower,
        ArrowRight: edge === "left" ? narrower : wider,
        Home: min_px,
        End: max_px,
      };
      const target = next[event.key];
      if (target === undefined) return;
      event.preventDefault();
      onCommit(target);
    },
  };
}

export function ResizeHandle({
  label,
  controls,
  min_px,
  max_px,
  edge,
  resize,
  onReset,
}: {
  label: string;
  controls: string;
  min_px: number;
  max_px: number;
  edge: "left" | "right";
  resize: ResizableWidth;
  /** Double-click: back to the default size. */
  onReset?: () => void;
}) {
  return (
    <div
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-orientation="vertical"
      aria-controls={controls}
      aria-valuemin={min_px}
      aria-valuemax={max_px}
      aria-valuenow={resize.width_px}
      onPointerDown={resize.onPointerDown}
      onKeyDown={resize.onKeyDown}
      onDoubleClick={onReset}
      className={`absolute inset-y-0 z-10 w-2 cursor-col-resize hover:bg-accent/30 ${
        edge === "left" ? "-left-1" : "-right-1"
      } ${resize.dragging ? "bg-accent/30" : ""} ${focusRing}`}
    />
  );
}
