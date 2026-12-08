// The Slabs results table (spec 19 step 3b-2): read from the engine while it is shown and
// again when the project, its model revision or its results change; the CSV is built by the
// engine and saved through the desktop app. Latest answer only.
import { create } from "zustand";
import { engineGet, engineGetBytes } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { saveCsvFile } from "../files/bridge";

export type Slabs = components["schemas"]["SlabsOut"];
const SOURCE = "Slabs";

interface SlabsState {
  key: string | null;
  table: Slabs | null;
  load: (key: string) => void;
  exportCsv: (fileName: string) => Promise<string | null>;
  reset: () => void;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

export const useSlabsStore = create<SlabsState>((set, get) => ({
  key: null,
  table: null,
  load: (key) => {
    if (get().key === key) return;
    set({ key });
    engineGet("/api/v1/results/slabs").then(
      (table) => {
        if (get().key === key) set({ table });
      },
      (error: unknown) => {
        if (get().key === key) useErrorStore.getState().report(SOURCE, message(error));
      },
    );
  },
  exportCsv: async (fileName) => {
    try {
      const bytes = await engineGetBytes("/api/v1/results/slabs.csv");
      const result = await saveCsvFile(fileName, bytes);
      return result.saved ? result.path : null;
    } catch (error) {
      useErrorStore.getState().report(SOURCE, message(error));
      return null;
    }
  },
  reset: () => set({ key: null, table: null }),
}));
