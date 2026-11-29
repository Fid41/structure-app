// Plan canvas navigation (spec 09 §2): pan with middle-drag or space + drag, zoom to the
// cursor with the wheel, zoom to fit with F. Also tracks the cursor's world position.
import { useEffect, useRef, useState, type RefObject } from "react";
import { useCanvasStore } from "./canvasStore";
import { WHEEL_ZOOM_FACTOR, panBy, screenToWorld, zoomAt, type ScreenPoint } from "./transform";
import { fitsPane } from "../shell/layoutStore";

const MIDDLE_BUTTON = 1;
const LEFT_BUTTON = 0;
/** A left press and release within this distance is a click, not a drag (interaction value). */
export const CLICK_SLOP_px = 4;

/** True while the user is typing in a field, where F and Space are text. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  );
}

export interface PanZoomState {
  /** Space is held: a left drag pans. */
  spaceHeld: boolean;
  panning: boolean;
}

export type CanvasClick = (at: ScreenPoint, modifiers: { shift: boolean }) => void;

/**
 * `onHover` gets the cursor's screen point inside the canvas (null when it leaves or a pan
 * starts), for snapping. `onClick` gets a left click that is not a pan (spec 10 tools).
 */
export function usePanZoom(
  ref: RefObject<HTMLElement | null>,
  fit: () => void,
  onHover: (at: ScreenPoint | null) => void = () => undefined,
  onClick: CanvasClick = () => undefined,
): PanZoomState {
  const [spaceHeld, setSpaceHeld] = useState(false);
  const [panning, setPanning] = useState(false);
  const spaceRef = useRef(false);
  const fitRef = useRef(fit);
  const hoverRef = useRef(onHover);
  const clickRef = useRef(onClick);
  useEffect(() => {
    fitRef.current = fit;
    hoverRef.current = onHover;
    clickRef.current = onClick;
  }, [fit, onHover, onClick]);

  useEffect(() => {
    const element = ref.current;
    if (element === null) return;
    const store = useCanvasStore.getState;
    let last: ScreenPoint | null = null;
    let pressedAt: ScreenPoint | null = null; // a left press that may become a click

    const local = (event: MouseEvent): ScreenPoint => {
      const rect = element.getBoundingClientRect();
      return { x: event.clientX - rect.left, y: event.clientY - rect.top };
    };

    const onWheel = (event: WheelEvent) => {
      const t = store().transform;
      if (t === null || event.deltaY === 0) return;
      event.preventDefault();
      const factor = event.deltaY < 0 ? WHEEL_ZOOM_FACTOR : 1 / WHEEL_ZOOM_FACTOR;
      store().setTransform(zoomAt(t, local(event), factor));
    };

    const onMouseDown = (event: MouseEvent) => {
      const pans =
        event.button === MIDDLE_BUTTON || (event.button === LEFT_BUTTON && spaceRef.current);
      if (!pans) {
        pressedAt = event.button === LEFT_BUTTON ? local(event) : null;
        return;
      }
      event.preventDefault(); // no middle-click autoscroll, no text selection
      last = { x: event.clientX, y: event.clientY };
      setPanning(true);
      hoverRef.current(null); // no snapping while panning
    };

    const onWindowMove = (event: MouseEvent) => {
      if (last === null) return;
      const t = store().transform;
      if (t !== null)
        store().setTransform(panBy(t, event.clientX - last.x, event.clientY - last.y));
      last = { x: event.clientX, y: event.clientY };
    };

    const onWindowUp = () => {
      if (last === null) return;
      last = null;
      setPanning(false);
    };

    const onMove = (event: MouseEvent) => {
      const t = store().transform;
      if (t === null) return;
      const at = local(event);
      store().setCursor(screenToWorld(t, at));
      if (last === null) hoverRef.current(at);
    };

    const onMouseUp = (event: MouseEvent) => {
      const from = pressedAt;
      pressedAt = null;
      if (from === null || event.button !== LEFT_BUTTON) return;
      const at = local(event);
      if (Math.hypot(at.x - from.x, at.y - from.y) > CLICK_SLOP_px) return;
      clickRef.current(at, { shift: event.shiftKey });
    };

    const onLeave = () => {
      store().setCursor(null);
      hoverRef.current(null);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (isTyping(event.target) || event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.code === "Space") {
        event.preventDefault(); // no page scroll
        spaceRef.current = true;
        setSpaceHeld(true);
      } else if ((event.key === "f" || event.key === "F") && !event.shiftKey && fitsPane("2d")) {
        // Shift+F is the foundation tool (spec 10 step 4b); F alone fits (in Split only
        // when the plan is the pane last used, spec 13 step 3).
        event.preventDefault();
        fitRef.current();
      }
    };

    const onKeyUp = (event: KeyboardEvent) => {
      if (event.code !== "Space") return;
      spaceRef.current = false;
      setSpaceHeld(false);
    };

    element.addEventListener("wheel", onWheel, { passive: false });
    element.addEventListener("mousedown", onMouseDown);
    element.addEventListener("mousemove", onMove);
    element.addEventListener("mouseup", onMouseUp);
    element.addEventListener("mouseleave", onLeave);
    window.addEventListener("mousemove", onWindowMove);
    window.addEventListener("mouseup", onWindowUp);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      element.removeEventListener("wheel", onWheel);
      element.removeEventListener("mousedown", onMouseDown);
      element.removeEventListener("mousemove", onMove);
      element.removeEventListener("mouseup", onMouseUp);
      element.removeEventListener("mouseleave", onLeave);
      window.removeEventListener("mousemove", onWindowMove);
      window.removeEventListener("mouseup", onWindowUp);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      store().setCursor(null);
    };
  }, [ref]);

  return { spaceHeld, panning };
}
