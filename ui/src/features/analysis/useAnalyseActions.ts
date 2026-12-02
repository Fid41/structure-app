// Analyse and Re-run out-of-date for the tab row and the Results ribbon (spec 17 step 2c):
// one place decides when they work and why not. The engine applies the same gate.
import { useProjectStore } from "../project/projectStore";
import { analyseGate } from "../validation/issueView";
import { useReportStale, useValidationStore } from "../validation/validationStore";
import { useAnalysisStore } from "./analysisStore";

export const RUNNING_REASON = "An analysis is running";
export const NOTHING_STALE_REASON = "Nothing is out of date";

export interface AnalyseAction {
  /** Why it cannot run now; null when it can. */
  reason: string | null;
  /** Tooltip while it can run. */
  hint: string;
  run: () => void;
}

/** How many results the engine marked out of date. */
export function useOutOfDateCount(): number {
  return useProjectStore(
    (s) => s.opened?.project.results.filter((r) => r.status === "out_of_date").length ?? 0,
  );
}

export function useAnalyseActions(): {
  analyse: AnalyseAction;
  design: AnalyseAction;
  rerun: AnalyseAction;
} {
  const report = useValidationStore((s) => s.report);
  const stale = useReportStale();
  const running = useAnalysisStore((s) => s.job !== null);
  const start = useAnalysisStore((s) => s.start);
  const outOfDate = useOutOfDateCount();
  const gate = analyseGate(report, stale);
  const blocked = running ? RUNNING_REASON : gate.blocked ? gate.reason : null;
  return {
    analyse: { reason: blocked, hint: gate.reason, run: () => void start("analyse") },
    design: {
      reason: blocked,
      hint: "Analyse the building and design its beams (spec 18)",
      run: () => void start("design"),
    },
    rerun: {
      reason: blocked ?? (outOfDate === 0 ? NOTHING_STALE_REASON : null),
      hint: `Analyse again and store the ${outOfDate} out-of-date results`,
      run: () => void start("rerun_stale"),
    },
  };
}
