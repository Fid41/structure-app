// The model check (spec 12 step 2): the engine's validation report, run on Validate and when
// a project opens. A full check of a 15-storey model takes ~0.4 s (measured), over the
// 200 ms the founder set for re-running after every edit, so after a model edit the report
// is shown "out of date" until Validate is pressed again (the engine's model revision moves
// on with every model edit, undo and redo, not with view changes). Only the latest answer
// is kept. A failed request goes to the Messages panel.
import { create } from "zustand";
import { enginePost } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useProjectStore } from "../project/projectStore";

export type ValidationReport = components["schemas"]["ValidationReportOut"];
export type Issue = components["schemas"]["IssueOut"];

interface ValidationState {
  report: ValidationReport | null;
  /** The engine's model revision the report was made at. */
  revision: number | null;
  running: boolean;
  validate: () => Promise<void>;
  clear: () => void;
}

let ticket = 0; // only the latest answer is kept

export const useValidationStore = create<ValidationState>()((set) => ({
  report: null,
  revision: null,
  running: false,
  validate: async () => {
    const mine = ++ticket;
    const revision = useProjectStore.getState().opened?.history.model_revision ?? null;
    set({ running: true });
    try {
      const report = await enginePost("/api/v1/validate");
      if (mine !== ticket) return;
      set({ report, revision, running: false });
      useErrorStore.getState().clearSource("Model check");
    } catch (error) {
      if (mine !== ticket) return;
      set({ running: false });
      useErrorStore
        .getState()
        .report("Model check", error instanceof Error ? error.message : String(error));
    }
  },
  clear: () => {
    ticket += 1;
    set({ report: null, revision: null, running: false });
  },
}));

/** The report no longer matches the model: a model edit, undo or redo since it was made. */
export function useReportStale(): boolean {
  const revision = useValidationStore((s) => s.revision);
  const report = useValidationStore((s) => s.report);
  const current = useProjectStore((s) => s.opened?.history.model_revision ?? null);
  return report !== null && revision !== current;
}
