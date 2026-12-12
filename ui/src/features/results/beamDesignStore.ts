// A designed element's stored design for the Calculations panel (beams spec 18 step 2b-1,
// slabs spec 19 step 3b-2): read again when the project, its model revision or that element's
// result changes. Latest answer only.
import { create } from "zustand";
import { EngineRequestError, engineGetAt } from "../../api/client";
import type { components } from "../../api/generated/schema";

export type BeamDesign = components["schemas"]["BeamDesignOut"];
export type SlabDesign = components["schemas"]["SlabDesignOut"];
export type FoundationDesign = components["schemas"]["FoundationDesignOut"];

interface DesignState<T> {
  key: string | null;
  design: T | null;
  error: string | null;
  load: (elementId: string, key: string) => void;
  reset: () => void;
}

const EMPTY = { key: null, design: null, error: null };

function createDesignStore<T>(read: (elementId: string) => Promise<T>) {
  return create<DesignState<T>>((set, get) => ({
    ...EMPTY,
    load: (elementId, key) => {
      if (get().key === key) return;
      set({ ...EMPTY, key });
      read(elementId).then(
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
}

export const useBeamDesignStore = createDesignStore((element_id) =>
  engineGetAt("/api/v1/results/{element_id}/design", { element_id }),
);

export const useSlabDesignStore = createDesignStore((element_id) =>
  engineGetAt("/api/v1/results/{element_id}/slab-design", { element_id }),
);

export const useFoundationDesignStore = createDesignStore((element_id) =>
  engineGetAt("/api/v1/results/{element_id}/foundation-design", { element_id }),
);
