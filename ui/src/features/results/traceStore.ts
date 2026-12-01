// The selected element's stored analysis trace (spec 17 step 4, 17b-1). The engine stores one
// trace per element per run; this store reads it for the element shown in the Calculations
// panel and reads it again when the model or that element's result changes. Latest only.
import { create } from "zustand";
import { EngineRequestError, engineGetAt } from "../../api/client";
import type { components } from "../../api/generated/schema";

export type Trace = components["schemas"]["TraceResponse"];

export interface TraceState {
  /** What the shown answer is for: element id | model revision | result hash. */
  key: string | null;
  trace: Trace | null;
  /** The element has no stored trace (not analysed yet). */
  missing: boolean;
  error: string | null;
  load: (elementId: string, key: string) => void;
  reset: () => void;
}

const EMPTY = { key: null, trace: null, missing: false, error: null };

export const useTraceStore = create<TraceState>((set, get) => ({
  ...EMPTY,
  load: (elementId, key) => {
    if (get().key === key) return;
    set({ ...EMPTY, key });
    engineGetAt("/api/v1/results/{element_id}/trace", { element_id: elementId }).then(
      (trace) => {
        if (get().key === key) set({ trace });
      },
      (error: unknown) => {
        if (get().key !== key) return;
        if (error instanceof EngineRequestError && error.status === 404) set({ missing: true });
        else set({ error: error instanceof Error ? error.message : String(error) });
      },
    );
  },
  reset: () => set(EMPTY),
}));
