// The import dialog's drawing preview (spec 11 step 2b): wheel zoom, drag to pan, click to
// set the base point. The click snaps to the nearest vertex of a ticked layer within 10 px (filled
// marker); with Alt held, or nothing near, it is a free point (hollow marker).
import { useEffect, useMemo, useRef, useState, type PointerEvent, type WheelEvent } from "react";
import { useCanvasColours } from "../canvas/useCanvasColours";
import { useElementSize } from "../canvas/useElementSize";
import { nearestVertex, type GeometryPoint, type PreparedGeometry } from "./geometry";
import {
  blitCache,
  cacheSize,
  fitBounds,
  renderLayers,
  toGeometry,
  toScreen,
  zoomAbout,
  type PreviewView,
} from "./previewRender";

export const SNAP_RADIUS_px = 10;
const SETTLE_ms = 150; // re-render sharp this long after the last pan or zoom
const CLICK_SLOP_px = 4;
const WHEEL_FACTOR = 1.15;
const FIT_MARGIN_px = 16;

export interface BasePoint {
  point: GeometryPoint;
  snapped: boolean;
}

interface Props {
  prepared: PreparedGeometry;
  visible: ReadonlySet<number>;
  base: BasePoint | null;
  onPick: (base: BasePoint) => void;
}

export function UnderlayPreview({ prepared, visible, base, onPick }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const cache = useRef<{ canvas: HTMLCanvasElement; view: PreviewView } | null>(null);
  const size = useElementSize(box);
  const colours = useCanvasColours();
  // A pan or zoom belongs to the drawing it was made on: a new drawing shows fitted again
  // (no effect needed to reset it).
  const [moved, setMoved] = useState<{ prepared: PreparedGeometry; view: PreviewView } | null>(
    null,
  );
  const setView = (next: PreviewView) => setMoved({ prepared, view: next });
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const dpr = window.devicePixelRatio || 1;
  const fitted = useMemo(
    () =>
      fitBounds(prepared.index.bounds, { width: size.width, height: size.height }, FIT_MARGIN_px),
    [prepared, size.width, size.height],
  );
  const shown = moved !== null && moved.prepared === prepared ? moved.view : fitted;

  // Render sharp into the cache once the view has settled; until then move the cache.
  useEffect(() => {
    const target = canvas.current;
    const context = target?.getContext("2d");
    if (target === null || target === undefined || !context || size.width === 0) return;
    const pixels = cacheSize(size, dpr);
    target.width = pixels.width;
    target.height = pixels.height;
    const held = cache.current;
    if (held !== null) blitCache(context, pixels, held.canvas, held.view, shown, dpr);
    const timer = window.setTimeout(
      () => {
        const fresh = document.createElement("canvas");
        fresh.width = pixels.width;
        fresh.height = pixels.height;
        const freshContext = fresh.getContext("2d");
        if (!freshContext) return;
        renderLayers(freshContext, pixels, shown, dpr, prepared.chunks, visible, colours.grid);
        cache.current = { canvas: fresh, view: shown };
        blitCache(context, pixels, fresh, shown, shown, dpr);
      },
      held === null ? 0 : SETTLE_ms,
    );
    return () => window.clearTimeout(timer);
  }, [shown, size, dpr, prepared, visible, colours.grid]);

  const local = (event: PointerEvent | WheelEvent) => {
    const rect = canvas.current?.getBoundingClientRect();
    return { x: event.clientX - (rect?.left ?? 0), y: event.clientY - (rect?.top ?? 0) };
  };

  const pick = (event: PointerEvent) => {
    const at = local(event);
    const point = toGeometry(shown, at.x, at.y);
    const vertex = event.altKey
      ? null
      : nearestVertex(prepared.index, point, SNAP_RADIUS_px / shown.scale, visible);
    onPick(
      vertex === null
        ? { point, snapped: false }
        : { point: { x: vertex.x, y: vertex.y }, snapped: true },
    );
  };

  const marker = base === null ? null : toScreen(shown, base.point.x, base.point.y);
  return (
    <div
      ref={box}
      className="relative h-64 w-full overflow-hidden rounded border border-border bg-bg"
    >
      <canvas
        ref={canvas}
        aria-label="Drawing preview: scroll to zoom, drag to pan, click to set the base point (Alt: no snapping)"
        className="block h-full w-full cursor-crosshair"
        onWheel={(event) => {
          const at = local(event);
          setView(zoomAbout(shown, at.x, at.y, event.deltaY < 0 ? WHEEL_FACTOR : 1 / WHEEL_FACTOR));
        }}
        onPointerDown={(event) => {
          drag.current = { x: event.clientX, y: event.clientY, moved: false };
        }}
        onPointerMove={(event) => {
          const start = drag.current;
          if (start === null) return;
          const dx = event.clientX - start.x;
          const dy = event.clientY - start.y;
          if (!start.moved && Math.hypot(dx, dy) <= CLICK_SLOP_px) return;
          drag.current = { x: event.clientX, y: event.clientY, moved: true };
          setView({ ...shown, tx: shown.tx + dx, ty: shown.ty + dy });
        }}
        onPointerUp={(event) => {
          const start = drag.current;
          drag.current = null;
          if (start !== null && !start.moved) pick(event);
        }}
      />
      {marker !== null && base !== null && (
        <span
          role="img"
          aria-label={base.snapped ? "Base point (snapped to a vertex)" : "Base point (free)"}
          className={`pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-accent ${base.snapped ? "bg-accent" : "bg-transparent"}`}
          style={{ left: marker.x, top: marker.y }}
        />
      )}
    </div>
  );
}
