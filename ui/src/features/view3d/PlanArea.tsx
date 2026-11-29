// The Elements tab's main area (spec 13 step 1): the 2D plan or the 3D view, with the view
// switch in the top-left corner (2D Plan | 3D | Split; Split comes in step 3). The 3D view
// and three.js load only when first shown (their own chunk).
import { lazy, Suspense } from "react";
import { focusRing } from "../../components/styles";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { useLayoutStore, type PlanView } from "../shell/layoutStore";

const View3D = lazy(() => import("./View3D").then((m) => ({ default: m.View3D })));

const VIEWS: { view: PlanView | "split"; label: string; reason?: string }[] = [
  { view: "2d", label: "2D Plan" },
  { view: "3d", label: "3D" },
  { view: "split", label: "Split", reason: "Coming in spec 13 step 3" },
];

export function PlanArea() {
  const planView = useLayoutStore((s) => s.planView);
  const setPlanView = useLayoutStore((s) => s.setPlanView);
  return (
    <div className="relative flex min-h-0 min-w-0 flex-1">
      {planView === "3d" ? (
        <Suspense fallback={<p className="m-auto text-sm text-text-muted">Loading the 3D view…</p>}>
          <View3D />
        </Suspense>
      ) : (
        <PlanCanvas />
      )}
      <div
        role="group"
        aria-label="Plan or 3D view"
        className="absolute left-3 top-3 z-10 flex overflow-hidden rounded border border-border bg-surface text-xs"
      >
        {VIEWS.map(({ view, label, reason }) => (
          <button
            key={view}
            type="button"
            aria-pressed={view === planView}
            disabled={reason !== undefined}
            title={reason}
            onClick={() => view !== "split" && setPlanView(view)}
            className={`px-2 py-1 ${
              view === planView ? "bg-selection text-text" : "text-text-muted hover:text-text"
            } disabled:cursor-not-allowed disabled:opacity-60 ${focusRing}`}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
