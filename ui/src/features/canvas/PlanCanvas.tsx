// 2D plan view (spec 09 step 3): Konva stage with the layers of spec 09 §2, grids drawn
// from the engine's view, pan / zoom / zoom to fit. Display only.
import { useCallback, useEffect, useMemo, useRef } from "react";
import { Layer, Stage } from "react-konva";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useCanvasStore } from "./canvasStore";
import { ElementLayer } from "./ElementLayer";
import { GridLayer } from "./GridLayer";
import { FIT_MARGIN_px, allGridShapes } from "./gridShapes";
import { SnapMarker } from "./SnapMarker";
import { snap, snapTargets, type ElementSegment } from "./snapping";
import { fitTo, type ScreenPoint } from "./transform";
import { useCanvasColours } from "./useCanvasColours";
import { useElementSize } from "./useElementSize";
import { usePanZoom } from "./usePanZoom";

/** Konva layers, bottom to top (spec 09 §2). Underlay arrives in spec 11, elements in 10. */
export const CANVAS_LAYERS = ["underlay", "grids", "elements", "selection", "annotations"] as const;

const NO_SEGMENTS: readonly ElementSegment[] = [];

/** `segments`: elements drawn as segments (snap endpoints / midpoints); none until spec 10. */
export function PlanCanvas({ segments = NO_SEGMENTS }: { segments?: readonly ElementSegment[] }) {
  const ref = useRef<HTMLElement>(null);
  const size = useElementSize(ref);
  const view = useGridsStoreysStore((state) => state.view);
  const transform = useCanvasStore((state) => state.transform);
  const fitted = useCanvasStore((state) => state.fitted);
  const zoomTarget = useCanvasStore((state) => state.zoomTarget);
  const selectedIds = useSelectionStore((state) => state.selectedIds);
  const setFitted = useCanvasStore((state) => state.setFitted);
  const colours = useCanvasColours();
  const extent = view?.plan_extent ?? null;
  const hasSize = size.width > 0 && size.height > 0;

  const fit = useCallback(() => {
    if (hasSize) setFitted(fitTo(extent, size, FIT_MARGIN_px));
  }, [extent, hasSize, size, setFitted]);

  // Until the user pans or zooms, the view fits the plan (also as grids load or change and
  // as the canvas resizes); afterwards only F fits.
  useEffect(() => {
    if (transform === null || fitted) fit();
    // `transform` is left out: a fit must not trigger another fit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitted, fit]);

  // Zoom to an extent asked for elsewhere (model tree: a grid); a user view, so the
  // plan no longer refits by itself.
  useEffect(() => {
    if (zoomTarget === null || !hasSize) return;
    const { setTransform, clearZoomTarget } = useCanvasStore.getState();
    setTransform(fitTo(zoomTarget, size, FIT_MARGIN_px));
    clearZoomTarget();
  }, [zoomTarget, hasSize, size]);

  const currentSnap = useCanvasStore((state) => state.snap);
  const targets = useMemo(() => snapTargets(view, segments), [view, segments]);
  const onHover = useCallback(
    (at: ScreenPoint | null) => {
      const { transform: t, setSnap } = useCanvasStore.getState();
      setSnap(at === null || t === null ? null : snap(at, t, targets));
    },
    [targets],
  );
  const { spaceHeld, panning } = usePanZoom(ref, fit, onHover);
  const selectedGrids = useMemo(() => selectedOfKind(selectedIds, "grid"), [selectedIds]);
  const selectedLines = useMemo(() => selectedOfKind(selectedIds, "gridline"), [selectedIds]);
  const shapes = useMemo(
    () =>
      transform === null ? null : allGridShapes(view, transform, selectedGrids, selectedLines),
    [view, transform, selectedGrids, selectedLines],
  );
  const withLines = view?.grids.filter((grid) => grid.lines.length > 0) ?? [];
  let hint: string | null = null;
  if (view !== null && withLines.length === 0)
    hint = "No grid lines yet. Add them in Grids & Storeys.";
  else if (withLines.length > 0 && withLines.every((grid) => !grid.visible)) {
    hint = "All grids are hidden. Show them in the model tree (Elements).";
  }
  const cursor = panning ? "cursor-grabbing" : spaceHeld ? "cursor-grab" : "cursor-crosshair";

  return (
    <section
      ref={ref}
      aria-label="Canvas"
      aria-describedby="canvas-help"
      className={`relative min-h-0 min-w-0 flex-1 overflow-hidden bg-bg ${cursor}`}
    >
      {hasSize && (
        <Stage width={size.width} height={size.height}>
          {CANVAS_LAYERS.map((name) => (
            <Layer key={name} name={name} listening={name !== "underlay" && name !== "grids"}>
              {name === "grids" && shapes !== null && (
                <GridLayer shapes={shapes} colours={colours} />
              )}
              {name === "elements" && transform !== null && segments.length > 0 && (
                <ElementLayer segments={segments} transform={transform} stroke={colours.text} />
              )}
              {name === "annotations" && currentSnap !== null && (
                <SnapMarker snap={currentSnap} colours={colours} />
              )}
            </Layer>
          ))}
        </Stage>
      )}
      {hint !== null && (
        <p className="pointer-events-none absolute left-3 top-3 text-sm text-text-muted">{hint}</p>
      )}
      <p id="canvas-help" className="sr-only">
        Pan with the middle mouse button or Space and drag; zoom with the wheel; F zooms to fit.
      </p>
    </section>
  );
}
