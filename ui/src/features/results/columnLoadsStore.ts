// The Column loads table (spec 17 step 4, 17b-2): read from the engine while the Results tab
// is shown and again when the project, its model revision or its results change; the CSV is
// built by the engine and saved through the desktop app. Latest answer only.
import { create } from "zustand";
import { engineGet, engineGetBytes } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { saveCsvFile } from "../files/bridge";

export type ColumnLoads = components["schemas"]["ColumnLoadsOut"];
const SOURCE = "Column loads";

interface ColumnLoadsState {
  key: string | null;
  table: ColumnLoads | null;
  load: (key: string) => void;
  /** Ask where to save the engine's CSV; the path saved, or null when cancelled or failed. */
  exportCsv: (fileName: string) => Promise<string | null>;
  reset: () => void;
}

export const useColumnLoadsStore = create<ColumnLoadsState>((set, get) => ({
  key: null,
  table: null,
  load: (key) => {
    if (get().key === key) return;
    set({ key });
    engineGet("/api/v1/results/column-loads").then(
      (table) => {
        if (get().key === key) set({ table });
      },
      (error: unknown) => {
        if (get().key !== key) return;
        useErrorStore
          .getState()
          .report(SOURCE, error instanceof Error ? error.message : String(error));
      },
    );
  },
  exportCsv: async (fileName) => {
    try {
      const bytes = await engineGetBytes("/api/v1/results/column-loads.csv");
      const result = await saveCsvFile(fileName, bytes);
      return result.saved ? result.path : null;
    } catch (error) {
      useErrorStore
        .getState()
        .report(SOURCE, error instanceof Error ? error.message : String(error));
      return null;
    }
  },
  reset: () => set({ key: null, table: null }),
}));
