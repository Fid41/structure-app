// Analyse and re-run out-of-date (spec 17 step 2c): starts an engine job, polls it, shows
// its progress, and when it ends refreshes the model view (statuses come from the engine's
// stored results). The summary line is the engine's job message; failures go to Messages.
// Nothing is computed here.
import { create } from "zustand";
import { engineGetAt, enginePost, enginePostActionAt } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";

export type Job = components["schemas"]["JobOut"];
export type JobKind = Job["kind"];

export const POLL_ms = 250;
const SOURCE = "Analysis";

interface AnalysisState {
  job: Job | null;
  /** The last finished run's summary ("Analysed 412 elements · 3 warnings"). */
  summary: string | null;
  start: (kind: JobKind) => Promise<void>;
  cancel: () => Promise<void>;
  /** Project closed or replaced: stop following the job (the engine kills it). */
  reset: () => void;
}

let generation = 0;

export const useAnalysisStore = create<AnalysisState>()((set, get) => {
  function report(error: unknown): void {
    const message = error instanceof Error ? error.message : String(error);
    useErrorStore.getState().report(SOURCE, message);
  }

  async function follow(job: Job, ticket: number): Promise<void> {
    let current = job;
    while (current.state === "running") {
      await new Promise((resolve) => setTimeout(resolve, POLL_ms));
      if (ticket !== generation) return;
      try {
        current = await engineGetAt("/api/v1/jobs/{job_id}", { job_id: job.id });
      } catch (error) {
        report(error);
        set({ job: null });
        return;
      }
      if (ticket !== generation) return;
      // A finished job's message shows as the summary, after the view is read again.
      if (current.state === "running") set({ job: current });
    }
    if (current.state === "failed") report(current.error ?? "the analysis failed");
    if (current.state === "done") {
      useErrorStore.getState().clearSource(SOURCE);
      await useGridsStoreysStore.getState().refresh(); // statuses first, then the summary
      if (ticket === generation) set({ summary: current.message });
    }
    if (ticket === generation) set({ job: null });
  }

  return {
    job: null,
    summary: null,
    start: async (kind) => {
      if (get().job !== null) return;
      const ticket = ++generation;
      try {
        const job =
          kind === "analyse"
            ? await enginePost("/api/v1/jobs/analyse")
            : kind === "design"
              ? await enginePost("/api/v1/jobs/design")
              : await enginePost("/api/v1/jobs/rerun-stale");
        set({ job, summary: null });
        await follow(job, ticket);
      } catch (error) {
        report(error);
      }
    },
    cancel: async () => {
      const job = get().job;
      if (job === null) return;
      generation++; // stop following; the engine stores nothing for a cancelled job
      set({ job: null });
      try {
        await enginePostActionAt("/api/v1/jobs/{job_id}/cancel", { job_id: job.id });
      } catch (error) {
        report(error);
      }
    },
    reset: () => {
      generation++;
      set({ job: null, summary: null });
    },
  };
});
