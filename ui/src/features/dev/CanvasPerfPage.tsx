// Dev-only page (`#/dev/canvas-perf`, spec 09 step 4b): the plan canvas with a recorded
// engine grid and 500 dummy beams. "Run pan test" pans for 3 s, one step per frame through
// the same store update a mouse pan makes, and reports the frame rate. Real mouse pans can be
// measured the same way from outside (Electron over CDP).
import { useEffect, useMemo, useState } from "react";
import plan from "../../api/generated/fixtures/plan-views.json";
import { Button } from "../../components/Button";
import { useCanvasStore } from "../canvas/canvasStore";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { panBy } from "../canvas/transform";
import { useGridsStoreysStore, type GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { dummyBeams, frameStats, type FrameStats } from "./canvasPerf";

export const PERF_BEAM_COUNT = 500;
const PAN_TEST_MS = 3000;
const PAN_STEP_PX = 3;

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

export function CanvasPerfPage() {
  const beams = useMemo(() => dummyBeams(PERF_BEAM_COUNT), []);
  const [result, setResult] = useState<FrameStats | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    useGridsStoreysStore.setState({ view: plan.grids_mm as GridsStoreysView });
    useCanvasStore.getState().reset();
  }, []);

  return (
    <div className="flex h-screen flex-col bg-bg font-sans text-text">
      <div className="flex items-center gap-3 border-b border-border bg-surface p-2 text-sm">
        <strong>Canvas performance</strong>
        <span>{PERF_BEAM_COUNT} dummy beams + recorded grids</span>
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
        <output data-testid="perf-result" className="font-mono tabular-nums">
          {result === null
            ? running
              ? "running…"
              : ""
            : `${result.fps.toFixed(1)} fps · p95 frame ${result.p95_frame_ms.toFixed(1)} ms · worst ${result.worst_frame_ms.toFixed(1)} ms · ${result.frames} frames`}
        </output>
      </div>
      <PlanCanvas segments={beams} />
    </div>
  );
}
