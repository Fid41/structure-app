// A designed column's stored design for the Calculations panel (spec 20 step 2d): read again
// when the project, its model revision or the column's result changes, and asked again every
// POLL_ms while the engine is still working out its suggestions. Latest answer only.
import { create } from "zustand";
import { EngineRequestError, engineGetAt } from "../../api/client";
import type { components } from "../../api/generated/schema";

export type ColumnDesign = components["schemas"]["ColumnDesignOut"];

export const POLL_ms = 500;

interface ColumnDesignState {
  key: string | null;
  design: ColumnDesign | null;
  error: string | null;
  load: (elementId: string, key: string) => void;
  reset: () => void;
}

const EMPTY = { key: null, design: null, error: null };

export const useColumnDesignStore = create<ColumnDesignState>((set, get) => {
  const read = (elementId: string, key: string) => {
    engineGetAt("/api/v1/results/{element_id}/column-design", { element_id: elementId }).then(
      (design) => {
        if (get().key !== key) return;
        set({ design });
        if (design.fixes_state === "working") {
          setTimeout(() => {
            if (get().key === key) read(elementId, key);
          }, POLL_ms);
        }
      },
      (error: unknown) => {
        if (get().key !== key) return;
        set({ error: error instanceof EngineRequestError ? error.message : String(error) });
      },
    );
  };
  return {
    ...EMPTY,
    load: (elementId, key) => {
      if (get().key === key) return;
      set({ ...EMPTY, key });
      read(elementId, key);
    },
    reset: () => set(EMPTY),
  };
});
