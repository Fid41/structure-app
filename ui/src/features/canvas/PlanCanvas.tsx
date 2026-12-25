// 2D plan view (spec 09 step 3; spec 10 steps 2b, 3b): Konva stage with the layers of spec
// 09 §2, grids and elements drawn from the engine's view, pan / zoom / zoom to fit, and the
// Select, Column, Beam, Slab, Wall and Foundation tools. Every placement is an engine
// command.
import { useCallback, useEffect, useMemo, useRef } from "react";
import { Layer, Line, Stage } from "react-konva";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { finishWall, onLowestStorey, useToolShortcuts } from "../editor/useEditorShortcuts";
import { supportAt, toggled } from "./foundations";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import { useCanvasStore } from "./canvasStore";
import { ElementLayer } from "./ElementLayer";
import { LabelHover } from "./LabelHover";
import { placeLabels } from "./planLabels";
import { LoadsLayer } from "./LoadsLayer";
import { useLoadsStore } from "../loads/loadsStore";
import { GridLayer } from "./GridLayer";
import { UnderlayLayer } from "./UnderlayLayer";
import { issueMarks } from "../validation/issueView";
import { useValidationStore } from "../validation/validationStore";
import { useDrawingGeometry } from "../underlay/planGeometryStore";
import { shownLayers, storeyUnderlay, useAltHeld } from "../underlay/shownUnderlay";
import { CantileverSlabEntry } from "./CantileverSlabEntry";
import { LengthEntry } from "./LengthEntry";
import { FIT_MARGIN_px, allGridShapes } from "./gridShapes";
import { SnapMarker } from "./SnapMarker";
import {
  NO_PANEL_HINT,
  NO_SNAP_HINT,
  beamNear,
  beamSegments,
  cantileverHint,
  elementAt,
  isPointTool,
  panelAt,
  panelTakenHint,
  placementAt,
  samePlace,
  storeyPlans,
  wallSegments,
  type PanelPlan,
} from "./placement";
import { SNAP_TOLERANCE_px, snap, snapTargets, type ElementSegment } from "./snapping";
import {
  fitTo,
  screenToWorld,
  worldToScreen,
  type ScreenPoint,
  type ViewTransform,
  type WorldPoint,
} from "./transform";
import { useCanvasColours, type CanvasColours } from "./useCanvasColours";
import { useElementSize } from "./useElementSize";
import { usePanZoom } from "./usePanZoom";
import { showMemberTab } from "../ribbon/contextualTab";

/** Konva layers, bottom to top (spec 09 §2). */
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
  const tool = useEditorStore((state) => state.tool);
  const wallPoints = useEditorStore((state) => state.wallPoints);
  const hoverPanel = useCanvasStore((state) => state.hoverPanel);
  const hoverBeam = useCanvasStore((state) => state.hoverBeam);
  const slabCantilever = useEditorStore((state) => state.slabCantilever);
  const showSizes = useLayoutStore((state) => state.showSizes);
  const currentStoreyId = useEditorStore((state) => state.currentStoreyId);
  const storeyId = view === null ? null : shownStoreyId(currentStoreyId, view.storeys);
  const plans = useMemo(() => storeyPlans(view, storeyId), [view, storeyId]);
  // Loads on the plan: Loads tab only (spec 14 step 2c)
  const onLoads = useLayoutStore((s) => s.mainView === "loads");
  const loadFilter = useLayoutStore((s) => s.loadFilter);
  const loadsList = useLoadsStore((s) => s.loads);
  const loadsPlan = onLoads && loadsList !== null ? loadsList.plan : null;
  const report = useValidationStore((state) => state.report);
  const marks = useMemo(() => issueMarks(report, storeyId), [report, storeyId]);
  const underlay = storeyUnderlay(view, storeyId);
  const shownUnderlay = underlay?.visible === true ? underlay : null;
  const underlayGeometry = useDrawingGeometry(shownUnderlay?.drawing_id ?? null);
  const underlaySnapOn = useLayoutStore((state) => state.underlaySnap);
  const altHeld = useAltHeld();
  const underlaySnap = useMemo(
    () =>
      underlaySnapOn && !altHeld && shownUnderlay !== null && underlayGeometry !== null
        ? {
            prepared: underlayGeometry,
            transform: shownUnderlay.transform,
            visible: shownLayers(underlayGeometry, shownUnderlay),
          }
        : null,
    [underlaySnapOn, altHeld, shownUnderlay, underlayGeometry],
  );
  const foundationSupports = useEditorStore((state) => state.foundationSupports);
  // The Foundation tool shows its picked supports in the accent colour instead of the
  // selection.
  const selected = useMemo(
    () =>
      new Set(tool === "foundation" ? foundationSupports : selectedOfKind(selectedIds, "element")),
    [selectedIds, tool, foundationSupports],
  );
  // Plan labels by zoom: which parts of each label fit, hidden rather than overlapping.
  const placed = useMemo(
    () => (transform === null ? null : placeLabels(plans, transform, showSizes, selected, marks)),
    [plans, transform, showSizes, selected, marks],
  );
  const currentSnap = useCanvasStore((state) => state.snap);
  const cursorAt = useCanvasStore((state) => state.cursor);
  const snapSegments = useMemo(
    () => [...segments, ...beamSegments(plans.beams), ...wallSegments(plans.walls)],
    [segments, plans.beams, plans.walls],
  );
  const targets = useMemo(
    () => snapTargets(view, snapSegments, underlaySnap),
    [view, snapSegments, underlaySnap],
  );
  const onHover = useCallback(
    (at: ScreenPoint | null) => {
      const {
        transform: t,
        setSnap,
        setHint,
        setHoverPanel,
        setHoverBeam,
      } = useCanvasStore.getState();
      const active = useEditorStore.getState().tool;
      if (active === "foundation") {
        // The Foundation tool picks columns and walls by their outline, not a snap.
        setSnap(null);
        setHoverPanel(null);
        setHoverBeam(null);
        setHint(null);
        return;
      }
      if (active === "slab") {
        // The slab tool picks a panel, not a snap.
        const world = at === null || t === null ? null : screenToWorld(t, at);
        const panel = world === null ? null : panelAt(world, plans.panels);
        // Outside every panel, the beam near the cursor takes a cantilever slab (Tab).
        const beam =
          world === null || t === null || panel !== null
            ? null
            : beamNear(world, plans.beams, SNAP_TOLERANCE_px / t.scale);
        setSnap(null);
        setHoverPanel(panel?.key ?? null);
        setHoverBeam(beam?.id ?? null);
        setHint(at === null ? null : beam !== null ? cantileverHint(beam.id) : panelHint(panel));
        return;
      }
      setHoverPanel(null);
      setHoverBeam(null);
      const snapped = at === null || t === null ? null : snap(at, t, targets);
      setSnap(snapped);
      const refused = at !== null && isPointTool(active) && placementAt(active, snapped) === null;
      setHint(refused && isPointTool(active) ? NO_SNAP_HINT[active] : null);
    },
    [targets, plans.panels, plans.beams],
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
      if (editor.tool === "foundation") {
        // Toggle the column or wall under the cursor (lowest storey only).
        const hit = onLowestStorey() ? supportAt(screenToWorld(t, at), plans) : null;
        if (hit !== null) editor.setFoundationSupports(toggled(editor.foundationSupports, hit));
        return;
      }
      const { command } = useGridsStoreysStore.getState();
      if (editor.tool === "slab") {
        // A point inside a free panel; the engine picks the panel again from it.
        const world = screenToWorld(t, at);
        const panel = panelAt(world, plans.panels);
        if (panel === null || panel.slab_id !== null) return;
        void command({
          type: "add_slab",
          storey_id: storeyId,
          at: { x_mm: world.x_mm, y_mm: world.y_mm },
        });
        return;
      }
      const snapped = snap(at, t, targets);
      const location = placementAt(editor.tool, snapped);
      if (location === null || snapped === null) return;
      if (editor.tool === "wall") {
        const last = editor.wallPoints.at(-1);
        // The second click of a double-click lands on the last point: not a new point.
        if (last !== undefined && samePlace(last.location, location)) return;
        editor.setWallPoints([...editor.wallPoints, { location, point: snapped.point }]);
        return;
      }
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
      onDoubleClick={tool === "wall" ? finishWall : undefined}
    >
      {hasSize && (
        <Stage width={size.width} height={size.height}>
          {CANVAS_LAYERS.map((name) => (
            <Layer key={name} name={name} listening={name !== "underlay" && name !== "grids"}>
              {name === "underlay" &&
                transform !== null &&
                shownUnderlay !== null &&
                underlayGeometry !== null && (
                  <UnderlayLayer
                    key={shownUnderlay.id}
                    underlay={shownUnderlay}
                    prepared={underlayGeometry}
                    transform={transform}
                    size={size}
                    colour={colours.grid}
                  />
                )}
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
                  labels={placed?.labels}
                  marks={marks}
                />
              )}
              {name === "selection" && transform !== null && tool === "slab" && (
                <HoverHighlight
                  name="panel-highlight"
                  item={plans.panels.find((p) => p.key === hoverPanel) ?? null}
                  transform={transform}
                  colours={colours}
                />
              )}
              {name === "selection" && transform !== null && tool === "slab" && (
                <HoverHighlight
                  name="beam-highlight"
                  item={beamOutline(plans.beams.find((b) => b.id === hoverBeam))}
                  transform={transform}
                  colours={colours}
                />
              )}
              {name === "annotations" && transform !== null && wallPoints.length > 0 && (
                <RubberBand
                  name="wall-preview"
                  points={[
                    ...wallPoints.map((p) => worldToScreen(transform, p.point)),
                    ...(currentSnap === null ? [] : [currentSnap.screen]),
                  ]}
                  colour={colours.accent}
                />
              )}
              {name === "annotations" && transform !== null && beamStart !== null && (
                <RubberBand
                  points={beamBand(
                    worldToScreen(transform, beamStart.point),
                    currentSnap?.screen ??
                      (cursorAt === null ? null : worldToScreen(transform, cursorAt)),
                  )}
                  colour={colours.accent}
                />
              )}
              {name === "annotations" &&
                transform !== null &&
                loadsPlan !== null &&
                storeyId !== null && (
                  <LoadsLayer
                    plan={loadsPlan}
                    slabs={plans.slabs}
                    storeyId={storeyId}
                    filter={loadFilter}
                    transform={transform}
                    colours={colours}
                    labels={placed?.labels ?? []}
                    marks={marks}
                  />
                )}
              {name === "annotations" && currentSnap !== null && (
                <SnapMarker snap={currentSnap} colours={colours} />
              )}
              {name === "annotations" && transform !== null && placed !== null && (
                <LabelHover
                  at={cursorAt}
                  plans={plans}
                  short={placed.short}
                  transform={transform}
                  colours={colours}
                />
              )}
            </Layer>
          ))}
        </Stage>
      )}
      {lengthEntry && beamStart !== null && storeyId !== null && (
        <LengthEntry storeyId={storeyId} />
      )}
      {slabCantilever !== null && storeyId !== null && <CantileverSlabEntry storeyId={storeyId} />}
      {altHeld && underlaySnapOn && shownUnderlay !== null && (
        <p className="pointer-events-none absolute bottom-3 left-3 text-sm text-text-muted">
          Underlay snaps off (Alt)
        </p>
      )}
      {hint !== null && (
        <p className="pointer-events-none absolute left-3 top-14 text-sm text-text-muted">{hint}</p>
      )}
      <p id="canvas-help" className="sr-only">
        Pan with the middle mouse button or Space and drag; zoom with the wheel; F zooms to fit.
        Tools: C column, B beam, S slab (click inside a closed panel), W wall (click points; Enter
        or double-click finishes, Backspace removes the last point), Esc cancels or returns to
        Select; R turns the selected columns 90°; U shows or hides the storey's underlay; hold Alt
        to place without underlay snaps. After a beam start, Tab types a cantilever length; with the
        slab tool next to a beam outside every panel, Tab types a cantilever slab projection.
        Shift+F foundation tool (lowest storey): click columns or walls, Ctrl+A picks the columns
        without a foundation, Enter places the foundation.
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
  showMemberTab(hit); // the contextual tab (spec 28)
  if (!shift) selection.select([key]);
  else if (selection.selectedIds.includes(key))
    selection.select(selection.selectedIds.filter((k) => k !== key));
  else selection.select([...selection.selectedIds, key]);
}

/** Status-bar hint over `panel` with the slab tool. */
function panelHint(panel: PanelPlan | null): string | null {
  if (panel === null) return NO_PANEL_HINT;
  return panel.slab_id === null ? null : panelTakenHint(panel.slab_id);
}

/** The beam being drawn: from its start to the snap (or the cursor); nothing without one. */
function beamBand(from: ScreenPoint, to: ScreenPoint | null): ScreenPoint[] {
  return to === null ? [] : [from, to];
}

/** A dashed line through `points` (screen): the beam or wall being drawn. */
function RubberBand({
  points,
  colour,
  name = "rubber-band",
}: {
  points: ScreenPoint[];
  colour: string;
  name?: string;
}) {
  if (points.length < 2) return null;
  return (
    <Line
      name={name}
      points={points.flatMap((p) => [p.x, p.y])}
      stroke={colour}
      strokeWidth={1}
      dash={[6, 4]}
      listening={false}
    />
  );
}

/** Fill strength of the hovered panel (display value). */
const PANEL_HIGHLIGHT_OPACITY = 0.25;

/** A beam's outline as a highlight item. */
function beamOutline(beam: { id: string; outline: WorldPoint[] } | undefined) {
  return beam === undefined ? null : { key: beam.id, polygon: beam.outline };
}

/** What the slab tool would use under the cursor (a panel, or the beam a cantilever slab
 * hangs off): accent outline and a light fill. */
function HoverHighlight({
  name,
  item,
  transform,
  colours,
}: {
  name: string;
  item: { key: string; polygon: readonly WorldPoint[] } | null;
  transform: ViewTransform;
  colours: CanvasColours;
}) {
  if (item === null) return null;
  const points = item.polygon.flatMap((p) => {
    const at = worldToScreen(transform, p);
    return [at.x, at.y];
  });
  return (
    <Line
      name={name}
      id={item.key}
      points={points}
      closed
      fill={colours.accent}
      opacity={PANEL_HIGHLIGHT_OPACITY}
      stroke={colours.accent}
      strokeWidth={2}
      listening={false}
    />
  );
}
