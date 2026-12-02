// A designed beam's stored design for the Calculations panel (spec 18 step 2b-1): read again
// when the project, its model revision or that beam's result changes. Latest answer only.
import { create } from "zustand";
import { EngineRequestError, engineGetAt } from "../../api/client";
import type { components } from "../../api/generated/schema";

export type BeamDesign = components["schemas"]["BeamDesignOut"];

interface BeamDesignState {
  key: string | null;
  design: BeamDesign | null;
  error: string | null;
  load: (elementId: string, key: string) => void;
  reset: () => void;
}

const EMPTY = { key: null, design: null, error: null };

export const useBeamDesignStore = create<BeamDesignState>((set, get) => ({
  ...EMPTY,
  load: (elementId, key) => {
    if (get().key === key) return;
    set({ ...EMPTY, key });
    engineGetAt("/api/v1/results/{element_id}/design", { element_id: elementId }).then(
      (design) => {
        if (get().key === key) set({ design });
      },
      (error: unknown) => {
        if (get().key !== key) return;
        const message = error instanceof EngineRequestError ? error.message : String(error);
        set({ error: message });
      },
    );
  },
  reset: () => set(EMPTY),
}));
