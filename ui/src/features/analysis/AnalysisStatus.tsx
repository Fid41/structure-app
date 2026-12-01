// Status bar part of the analysis (spec 17 step 2c): the running job's progress line with
// Cancel, or the last run's summary, and the count of out-of-date results. Texts are the
// engine's.
import { focusRing } from "../../components/styles";
import { useAnalysisStore } from "./analysisStore";
import { useOutOfDateCount } from "./useAnalyseActions";

export function AnalysisStatus() {
  const job = useAnalysisStore((s) => s.job);
  const summary = useAnalysisStore((s) => s.summary);
  const cancel = useAnalysisStore((s) => s.cancel);
  const outOfDate = useOutOfDateCount();
  return (
    <>
      <span className={outOfDate > 0 ? "text-status-out-of-date" : ""}>
        ⟳ <span className="font-mono tabular-nums">{outOfDate}</span> out of date
      </span>
      {job !== null ? (
        <span role="status" aria-label="Analysis" className="flex items-center gap-2 text-text">
          <span>{job.message}</span>
          {job.state === "running" && (
            <button
              type="button"
              onClick={() => void cancel()}
              className={`rounded px-1 text-text-muted hover:text-text ${focusRing}`}
            >
              Cancel
            </button>
          )}
        </span>
      ) : (
        summary !== null && (
          <span role="status" aria-label="Analysis" className="text-text">
            {summary}
          </span>
        )
      )}
    </>
  );
}
