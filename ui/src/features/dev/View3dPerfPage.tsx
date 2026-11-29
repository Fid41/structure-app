// Dev-only page (`#/dev/view3d-perf`, spec 13 step 3): the 3D view of a generated 15-storey
// building (2 584 elements, `view3dPerf.ts`), alone or in Split beside the plan canvas with
// the recorded grids and 500 dummy beams. "Record frames (3 s)" counts the frames drawn while
// the view is turned, by a real mouse drag over CDP (Electron) or by hand, and reports fps,
// p95 and the worst frame. Not in production builds.
import { useMemo, useState } from "react";
import plan from "../../api/generated/fixtures/plan-views.json";
import { Button } from "../../components/Button";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { View3D } from "../view3d/View3D";
import { dummyBeams, frameStats, type FrameStats } from "./canvasPerf";
import { FIFTEEN_STOREY_ELEMENTS, fifteenStoreys } from "./view3dPerf";

const RECORD_MS = 3000;
const PLAN_BEAMS = 500;

function recordFrames(): Promise<FrameStats> {
  return new Promise((resolve) => {
    const stamps: number[] = [];
    const frame = (now: number) => {
      stamps.push(now);
      if (now - (stamps[0] ?? now) < RECORD_MS) requestAnimationFrame(frame);
      else resolve(frameStats(stamps));
    };
    requestAnimationFrame(frame);
  });
}

export function View3dPerfPage() {
  const model = useMemo(() => fifteenStoreys(), []);
  const beams = useMemo(() => dummyBeams(PLAN_BEAMS), []);
  const [split, setSplit] = useState(false);
  const [stats, setStats] = useState<FrameStats | null>(null);
  const [recording, setRecording] = useState(false);
  const showSplit = () => {
    useGridsStoreysStore.setState({ view: plan.grids_mm as ModelView });
    setSplit(true);
  };
  return (
    <main className="flex h-screen flex-col bg-bg text-text">
      <header className="flex items-center gap-2 border-b border-border p-2 text-sm">
        <h1 className="font-semibold">3D performance</h1>
        <span className="text-text-muted">
          15 storeys, {String(FIFTEEN_STOREY_ELEMENTS)} elements
        </span>
        <Button variant="secondary" onClick={() => setSplit(false)} disabled={!split}>
          3D only
        </Button>
        <Button variant="secondary" onClick={showSplit} disabled={split}>
          Split with plan
        </Button>
        <Button
          disabled={recording}
          onClick={() => {
            setRecording(true);
            void recordFrames().then((s) => {
              setStats(s);
              setRecording(false);
            });
          }}
        >
          Record frames (3 s)
        </Button>
        <output data-testid="view3d-stats" className="font-mono">
          {stats === null
            ? ""
            : `${stats.fps.toFixed(1)} fps · p95 ${stats.p95_frame_ms.toFixed(1)} ms · worst ${stats.worst_frame_ms.toFixed(1)} ms · ${String(stats.frames)} frames`}
        </output>
      </header>
      <div className="flex min-h-0 flex-1">
        {split && (
          <div className="relative flex min-h-0 w-1/2 min-w-0">
            <PlanCanvas segments={beams} />
          </div>
        )}
        <div className="relative flex min-h-0 min-w-0 flex-1">
          <View3D model={model} />
        </div>
      </div>
    </main>
  );
}
