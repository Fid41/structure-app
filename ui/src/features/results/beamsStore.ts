// The Beams results table (spec 18 step 2b-2): read from the engine while it is shown and
// again when the project, its model revision or its results change; the CSV is built by the
// engine and saved through the desktop app. Latest answer only.
import { create } from "zustand";
import { engineGet, engineGetBytes } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { saveCsvFile } from "../files/bridge";

export type Beams = components["schemas"]["BeamsOut"];
const SOURCE = "Beams";

interface BeamsState {
  key: string | null;
  table: Beams | null;
  load: (key: string) => void;
  exportCsv: (fileName: string) => Promise<string | null>;
  reset: () => void;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

export const useBeamsStore = create<BeamsState>((set, get) => ({
  key: null,
  table: null,
  load: (key) => {
    if (get().key === key) return;
    set({ key });
    engineGet("/api/v1/results/beams").then(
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
      const bytes = await engineGetBytes("/api/v1/results/beams.csv");
      const result = await saveCsvFile(fileName, bytes);
      return result.saved ? result.path : null;
    } catch (error) {
      useErrorStore.getState().report(SOURCE, message(error));
      return null;
    }
  },
  reset: () => set({ key: null, table: null }),
}));
