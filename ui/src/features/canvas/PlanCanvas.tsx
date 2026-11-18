// 2D plan view (spec 09 step 3; spec 10 step 2b): Konva stage with the layers of spec 09
// §2, grids and elements drawn from the engine's view, pan / zoom / zoom to fit, and the
// Select, Column and Beam tools. Every placement is an engine command.
import { useCallback, useEffect, useMemo, useRef } from "react";
import { Layer, Line, Stage } from "react-konva";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useToolShortcuts } from "../editor/useEditorShortcuts";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import { CanvasToolbar } from "./CanvasToolbar";
import { useCanvasStore } from "./canvasStore";
import { ElementLayer } from "./ElementLayer";
import { GridLayer } from "./GridLayer";
import { LengthEntry } from "./LengthEntry";
import { FIT_MARGIN_px, allGridShapes } from "./gridShapes";
import { SnapMarker } from "./SnapMarker";
import { NO_SNAP_HINT, beamSegments, elementAt, placementAt, storeyPlans } from "./placement";
import { snap, snapTargets, type ElementSegment } from "./snapping";
import { fitTo, screenToWorld, worldToScreen, type ScreenPoint } from "./transform";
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

  useToolShortcuts();
  const beamStart = useEditorStore((state) => state.beamStart);
  const lengthEntry = useEditorStore((state) => state.lengthEntry);
  const showSizes = useLayoutStore((state) => state.showSizes);
  const currentStoreyId = useEditorStore((state) => state.currentStoreyId);
  const storeyId = view === null ? null : shownStoreyId(currentStoreyId, view.storeys);
  const plans = useMemo(() => storeyPlans(view, storeyId), [view, storeyId]);
  const selected = useMemo(() => new Set(selectedOfKind(selectedIds, "element")), [selectedIds]);
  const currentSnap = useCanvasStore((state) => state.snap);
  const cursorAt = useCanvasStore((state) => state.cursor);
  const snapSegments = useMemo(
    () => [...segments, ...beamSegments(plans.beams)],
    [segments, plans.beams],
  );
  const targets = useMemo(() => snapTargets(view, snapSegments), [view, snapSegments]);
  const onHover = useCallback(
    (at: ScreenPoint | null) => {
      const { transform: t, setSnap, setHint } = useCanvasStore.getState();
      const snapped = at === null || t === null ? null : snap(at, t, targets);
      setSnap(snapped);
      const active = useEditorStore.getState().tool;
      const refused = at !== null && active !== "select" && placementAt(active, snapped) === null;
      setHint(refused ? NO_SNAP_HINT[active] : null);
    },
    [targets],
  );
  const onClick = useCallback(
    (at: ScreenPoint, { shift }: { shift: boolean }) => {
      const t = useCanvasStore.getState().transform;
      if (t === null || storeyId === null) return;
      const editor = useEditorStore.getState();
      if (editor.tool === "select") {
        selectAt(elementAt(screenToWorld(t, at), plans), shift);
        return;
      }
      const snapped = snap(at, t, targets);
      const location = placementAt(editor.tool, snapped);
      if (location === null || snapped === null) return;
      const { command } = useGridsStoreysStore.getState();
      if (editor.tool === "column") {
        void command({ type: "add_column", at: location, storey_from: storeyId });
        return;
      }
      const start = editor.beamStart;
      const next = { location, point: snapped.point, lines: snapped.source.lines };
      if (start === null) {
        editor.setBeamStart(next);
        return;
      }
      void command({ type: "add_beam", storey_id: storeyId, start: start.location, end: location });
      editor.setBeamStart(editor.chain ? next : null);
    },
    [plans, storeyId, targets],
  );
  const { spaceHeld, panning } = usePanZoom(ref, fit, onHover, onClick);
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
              {name === "elements" && transform !== null && (
                <ElementLayer
                  segments={segments}
                  transform={transform}
                  colours={colours}
                  plans={plans}
                  selected={selected}
                  showSizes={showSizes}
                />
              )}
              {name === "annotations" && transform !== null && beamStart !== null && (
                <RubberBand
                  from={worldToScreen(transform, beamStart.point)}
                  to={
                    currentSnap?.screen ??
                    (cursorAt === null ? null : worldToScreen(transform, cursorAt))
                  }
                  colour={colours.accent}
                />
              )}
              {name === "annotations" && currentSnap !== null && (
                <SnapMarker snap={currentSnap} colours={colours} />
              )}
            </Layer>
          ))}
        </Stage>
      )}
      {view !== null && <CanvasToolbar />}
      {lengthEntry && beamStart !== null && storeyId !== null && (
        <LengthEntry storeyId={storeyId} />
      )}
      {hint !== null && (
        <p className="pointer-events-none absolute left-3 top-14 text-sm text-text-muted">{hint}</p>
      )}
      <p id="canvas-help" className="sr-only">
        Pan with the middle mouse button or Space and drag; zoom with the wheel; F zooms to fit.
        Tools: C column, B beam, Esc cancels or returns to Select; R turns the selected columns 90°.
        After a beam start, Tab types a cantilever length.
      </p>
    </section>
  );
}

/** Select tool click: the element alone, or Shift to add or remove it; empty space clears
 * (Shift on empty space keeps the selection). */
function selectAt(hit: string | null, shift: boolean): void {
  const selection = useSelectionStore.getState();
  if (hit === null) {
    if (!shift) selection.clear();
    return;
  }
  const key = selectionKey("element", hit);
  if (!shift) selection.select([key]);
  else if (selection.selectedIds.includes(key))
    selection.select(selection.selectedIds.filter((k) => k !== key));
  else selection.select([...selection.selectedIds, key]);
}

/** The beam being drawn: from its start to the snap (or the cursor). */
function RubberBand({
  from,
  to,
  colour,
}: {
  from: ScreenPoint;
  to: ScreenPoint | null;
  colour: string;
}) {
  if (to === null) return null;
  return (
    <Line
      name="rubber-band"
      points={[from.x, from.y, to.x, to.y]}
      stroke={colour}
      strokeWidth={1}
      dash={[6, 4]}
      listening={false}
    />
  );
}
