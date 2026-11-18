// Plan canvas navigation (spec 09 §2): pan with middle-drag or space + drag, zoom to the
// cursor with the wheel, zoom to fit with F. Also tracks the cursor's world position.
import { useEffect, useRef, useState, type RefObject } from "react";
import { useCanvasStore } from "./canvasStore";
import { WHEEL_ZOOM_FACTOR, panBy, screenToWorld, zoomAt, type ScreenPoint } from "./transform";

const MIDDLE_BUTTON = 1;
const LEFT_BUTTON = 0;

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

/**
 * `onHover` gets the cursor's screen point inside the canvas (null when it leaves or a pan
 * starts), for snapping.
 */
export function usePanZoom(
  ref: RefObject<HTMLElement | null>,
  fit: () => void,
  onHover: (at: ScreenPoint | null) => void = () => undefined,
): PanZoomState {
  const [spaceHeld, setSpaceHeld] = useState(false);
  const [panning, setPanning] = useState(false);
  const spaceRef = useRef(false);
  const fitRef = useRef(fit);
  const hoverRef = useRef(onHover);
  useEffect(() => {
    fitRef.current = fit;
    hoverRef.current = onHover;
  }, [fit, onHover]);

  useEffect(() => {
    const element = ref.current;
    if (element === null) return;
    const store = useCanvasStore.getState;
    let last: ScreenPoint | null = null;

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
      if (!pans) return;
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
      } else if (event.key === "f" || event.key === "F") {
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
    element.addEventListener("mouseleave", onLeave);
    window.addEventListener("mousemove", onWindowMove);
    window.addEventListener("mouseup", onWindowUp);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      element.removeEventListener("wheel", onWheel);
      element.removeEventListener("mousedown", onMouseDown);
      element.removeEventListener("mousemove", onMove);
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
