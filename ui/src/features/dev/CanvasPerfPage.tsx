// Dev-only page (`#/dev/canvas-perf`, spec 09 step 4b; spec 11 step 3b): the plan canvas
// with a recorded engine grid, 500 dummy beams and, optionally, a 200 000-entity dummy
// underlay. "Run pan test" pans for 3 s, one step per frame through the same store update a
// mouse pan makes, and reports the frame rate. "Measure redraw" times the underlay's sharp
// render (the work done after a gesture) at the current view. Real mouse pans can be
// measured the same way from outside (Electron over CDP).
import { useEffect, useMemo, useState } from "react";
import plan from "../../api/generated/fixtures/plan-views.json";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { useCanvasStore } from "../canvas/canvasStore";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { panBy } from "../canvas/transform";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { prepareGeometry, type PreparedGeometry } from "../underlay/geometry";
import { usePlanGeometryStore } from "../underlay/planGeometryStore";
import { drawTexts, planMatrix } from "../underlay/planRender";
import { cacheSize, strokeLayers } from "../underlay/previewRender";
import { dummyBeams, dummyUnderlay, frameStats, type FrameStats } from "./canvasPerf";

export const PERF_BEAM_COUNT = 500;
export const PERF_UNDERLAY_ENTITIES = 200_000;
const PAN_TEST_MS = 3000;
const PAN_STEP_PX = 3;
const REDRAW_RUNS = 5;
const TRANSFORM = { a: 0.1, b: 0, c: 0, d: 0.1, e: 0, f: 0 }; // stored 0.1 mm → world mm

function runPanTest(): Promise<FrameStats> {
  return new Promise((resolve) => {
    const stamps: number[] = [];
    let direction = 1;
    const frame = (now: number) => {
      stamps.push(now);
      const { transform, setTransform } = useCanvasStore.getState();
      if (transform !== null) {
        if (stamps.length % 120 === 0) direction = -direction;
        setTransform(panBy(transform, direction * PAN_STEP_PX, direction * PAN_STEP_PX * 0.5));
      }
      if (now - (stamps[0] ?? now) < PAN_TEST_MS) requestAnimationFrame(frame);
      else resolve(frameStats(stamps));
    };
    requestAnimationFrame(frame);
  });
}

/** The grid view with one storey carrying the dummy underlay (drawing "PERF"). */
function perfView(withUnderlay: boolean): ModelView {
  const view = plan.grids_mm as ModelView;
  if (!withUnderlay) return view;
  const storey = { ...(plan.sample as ModelView).storeys[0], id: "PERF", name: "Perf" };
  const underlay = {
    ...((plan.sample as ModelView).underlays[0] ?? {}),
    id: "PERF",
    storey_id: "PERF",
    drawing_id: "PERF",
    visible: true,
    opacity_percent: 40,
    transform: TRANSFORM,
    layers: ["A-COLS", "A-WALL", "A-DOOR", "A-TEXT"].map((name) => ({
      name,
      entity_count: 0,
      visible_in_file: true,
      shown: true,
    })),
  };
  return { ...view, storeys: [storey], underlays: [underlay] } as ModelView;
}

/** Median time (ms) of the underlay's sharp render at the current view. */
function measureRedraw(prepared: PreparedGeometry): number {
  const t = useCanvasStore.getState().transform;
  const canvas = document.querySelector("section[aria-label='Canvas']");
  if (t === null || canvas === null) return NaN;
  const dpr = window.devicePixelRatio || 1;
  const pixels = cacheSize({ width: canvas.clientWidth, height: canvas.clientHeight }, dpr);
  const visible = new Set(prepared.layers.map((_, i) => i));
  const m = planMatrix(t, TRANSFORM);
  const grey = getComputedStyle(document.documentElement).getPropertyValue(
    "--token-text-secondary",
  );
  const times: number[] = [];
  for (let run = 0; run < REDRAW_RUNS; run++) {
    const target = document.createElement("canvas");
    target.width = pixels.width;
    target.height = pixels.height;
    const ctx = target.getContext("2d");
    if (!ctx) return NaN;
    const start = performance.now();
    strokeLayers(ctx, pixels, m, dpr, prepared.chunks, visible, grey);
    drawTexts(ctx, pixels, m, dpr, prepared.texts, visible, grey, "sans-serif");
    ctx.getImageData(0, 0, 1, 1); // wait for the GPU to finish the drawing
    times.push(performance.now() - start);
  }
  return [...times].sort((a, b) => a - b)[Math.floor(REDRAW_RUNS / 2)] ?? NaN;
}

export function CanvasPerfPage() {
  const beams = useMemo(() => dummyBeams(PERF_BEAM_COUNT), []);
  const [result, setResult] = useState<FrameStats | null>(null);
  const [running, setRunning] = useState(false);
  const [underlay, setUnderlay] = useState<{ prepared: PreparedGeometry; ms: number } | null>(null);
  const [redraw, setRedraw] = useState<number | null>(null);

  useEffect(() => {
    useCanvasStore.getState().reset();
  }, []);
  useEffect(() => {
    useGridsStoreysStore.setState({ view: perfView(underlay !== null) });
    usePlanGeometryStore.setState({
      drawings: underlay === null ? {} : { PERF: underlay.prepared },
    });
  }, [underlay]);

  const toggleUnderlay = (on: boolean) => {
    setRedraw(null);
    if (!on) return setUnderlay(null);
    const start = performance.now();
    const prepared = prepareGeometry(dummyUnderlay(PERF_UNDERLAY_ENTITIES));
    setUnderlay({ prepared, ms: performance.now() - start });
  };

  return (
    <div className="flex h-screen flex-col bg-bg font-sans text-text">
      <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface p-2 text-sm">
        <strong>Canvas performance</strong>
        <span>{PERF_BEAM_COUNT} dummy beams + recorded grids</span>
        <Checkbox
          label={`Underlay (${PERF_UNDERLAY_ENTITIES.toLocaleString("en-GB")} entities)`}
          checked={underlay !== null}
          onChange={(event) => toggleUnderlay(event.target.checked)}
        />
        <Button
          disabled={running}
          onClick={() => {
            setRunning(true);
            void runPanTest().then((stats) => {
              setResult(stats);
              setRunning(false);
            });
          }}
        >
          Run pan test (3 s)
        </Button>
        <Button
          disabled={underlay === null}
          onClick={() => underlay && setRedraw(measureRedraw(underlay.prepared))}
        >
          Measure redraw
        </Button>
        <output data-testid="perf-result" className="font-mono tabular-nums">
          {result === null
            ? running
              ? "running…"
              : ""
            : `${result.fps.toFixed(1)} fps · p95 frame ${result.p95_frame_ms.toFixed(1)} ms · worst ${result.worst_frame_ms.toFixed(1)} ms · ${result.frames} frames`}
        </output>
        <output data-testid="perf-underlay" className="font-mono tabular-nums">
          {underlay === null
            ? ""
            : `prepare ${underlay.ms.toFixed(0)} ms${redraw === null ? "" : ` · redraw ${redraw.toFixed(1)} ms`}`}
        </output>
      </div>
      <PlanCanvas segments={beams} />
    </div>
  );
}
