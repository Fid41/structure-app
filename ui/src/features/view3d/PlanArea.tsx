// The Elements tab's main area (spec 13): the 2D plan, the 3D view, or both side by side
// (Split, step 3), with the view switch in the top-left corner. In Split a divider between
// the panes is dragged or moved with ← → (Home / End to the limits), double-click resets it
// to 50/50; the ratio is remembered and neither pane gets narrower than 320 px. The pane last
// used takes F and Zoom to fit (thin accent outline). Selection and the current storey are
// shared stores, so the two panes always agree. The 3D view and three.js load only when
// first shown (their own chunk).
import { StoreyPicker } from "../canvas/StoreyPicker";
import { lazy, Suspense, useCallback, useRef } from "react";
import { ResizeHandle, useResizableWidth } from "../../components/ResizeHandle";
import { focusRing } from "../../components/styles";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { useEscapeShortcut } from "../editor/useEditorShortcuts";
import { useElementSize } from "../canvas/useElementSize";
import {
  SPLIT_DEFAULT_RATIO,
  SPLIT_MIN_PANE_PX,
  useLayoutStore,
  type PlanPane,
  type PlanView,
} from "../shell/layoutStore";

const View3D = lazy(() => import("./View3D").then((m) => ({ default: m.View3D })));

const VIEWS: { view: PlanView; label: string }[] = [
  { view: "2d", label: "2D Plan" },
  { view: "3d", label: "3D" },
  { view: "split", label: "Split" },
];

function Lazy3D() {
  return (
    <Suspense fallback={<p className="m-auto text-sm text-text-muted">Loading the 3D view…</p>}>
      <View3D />
    </Suspense>
  );
}

export function PlanArea() {
  const planView = useLayoutStore((s) => s.planView);
  const setPlanView = useLayoutStore((s) => s.setPlanView);
  useEscapeShortcut(planView === "3d");
  return (
    <div className="relative flex min-h-0 min-w-0 flex-1">
      {planView === "split" ? <SplitPanes /> : planView === "3d" ? <Lazy3D /> : <PlanCanvas />}
      <div className="absolute left-3 top-3 z-20 flex items-center gap-2">
        <div
          role="group"
          aria-label="Plan or 3D view"
          className="flex overflow-hidden rounded border border-border bg-surface text-xs"
        >
          {VIEWS.map(({ view, label }) => (
            <button
              key={view}
              type="button"
              aria-pressed={view === planView}
              onClick={() => setPlanView(view)}
              className={`px-2 py-1 ${
                view === planView ? "bg-selection text-text" : "text-text-muted hover:text-text"
              } ${focusRing}`}
            >
              {label}
            </button>
          ))}
        </div>
        <StoreyPicker />
      </div>
    </div>
  );
}

/** The width limits of the 2D pane for a split `width_px` wide. */
export function splitLimits(width_px: number): { min_px: number; max_px: number } {
  if (width_px < 2 * SPLIT_MIN_PANE_PX) return { min_px: width_px / 2, max_px: width_px / 2 };
  return { min_px: SPLIT_MIN_PANE_PX, max_px: width_px - SPLIT_MIN_PANE_PX };
}

function SplitPanes() {
  const ref = useRef<HTMLDivElement>(null);
  const width_px = useElementSize(ref).width;
  const ratio = useLayoutStore((s) => s.splitRatio);
  const setRatio = useLayoutStore((s) => s.setSplitRatio);
  const active = useLayoutStore((s) => s.activePane);
  const setActive = useLayoutStore((s) => s.setActivePane);
  const { min_px, max_px } = splitLimits(width_px);
  const clamp = useCallback(
    (w: number) => Math.round(Math.min(max_px, Math.max(min_px, w))),
    [min_px, max_px],
  );
  const commit = useCallback(
    (w: number) => {
      if (width_px > 0) setRatio(clamp(w) / width_px);
    },
    [width_px, clamp, setRatio],
  );
  const resize = useResizableWidth({
    stored_px: clamp(ratio * width_px),
    min_px,
    max_px,
    edge: "right",
    clamp,
    onCommit: commit,
  });
  const pane = (which: PlanPane) => ({
    onPointerDownCapture: () => setActive(which),
    onFocusCapture: () => setActive(which),
    className: `relative flex min-h-0 min-w-0 ${
      active === which ? "outline outline-1 -outline-offset-1 outline-accent" : ""
    }`,
  });
  return (
    <div ref={ref} className="flex min-h-0 min-w-0 flex-1">
      <div
        id="split-2d"
        aria-label="2D pane"
        {...pane("2d")}
        style={{ width: resize.width_px, flex: "none" }}
      >
        <PlanCanvas />
        <ResizeHandle
          label="Resize the split"
          controls="split-2d"
          min_px={Math.round(min_px)}
          max_px={Math.round(max_px)}
          edge="right"
          resize={resize}
          onReset={() => setRatio(SPLIT_DEFAULT_RATIO)}
        />
      </div>
      <div aria-label="3D pane" {...pane("3d")} style={{ flex: "1 1 0" }}>
        <div aria-hidden="true" className="w-px shrink-0 bg-border" />
        <Lazy3D />
      </div>
    </div>
  );
}
