// The Slabs (spec 19 step 3b-2) and Columns (spec 20 step 2d) results tables: read from the engine while it is shown and
// again when the project, its model revision or its results change; the CSV is built by the
// engine and saved through the desktop app. Latest answer only.
import { create } from "zustand";
import { engineGet, engineGetBytes } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { saveCsvFile } from "../files/bridge";

export type Slabs = components["schemas"]["SlabsOut"];
export type Columns = components["schemas"]["ColumnsOut"];

interface TableState<T> {
  key: string | null;
  table: T | null;
  load: (key: string) => void;
  exportCsv: (fileName: string) => Promise<string | null>;
  reset: () => void;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

function createTableStore<T>(
  source: "Slabs" | "Columns" | "Foundations",
  read: () => Promise<T>,
  csv: () => Promise<Uint8Array>,
) {
  return create<TableState<T>>((set, get) => ({
    key: null,
    table: null,
    load: (key) => {
      if (get().key === key) return;
      set({ key });
      read().then(
        (table) => {
          if (get().key === key) set({ table });
        },
        (error: unknown) => {
          if (get().key === key) useErrorStore.getState().report(source, message(error));
        },
      );
    },
    exportCsv: async (fileName) => {
      try {
        const bytes = await csv();
        const result = await saveCsvFile(fileName, bytes);
        return result.saved ? result.path : null;
      } catch (error) {
        useErrorStore.getState().report(source, message(error));
        return null;
      }
    },
    reset: () => set({ key: null, table: null }),
  }));
}

export const useSlabsStore = createTableStore(
  "Slabs",
  () => engineGet("/api/v1/results/slabs"),
  () => engineGetBytes("/api/v1/results/slabs.csv"),
);

export const useColumnsStore = createTableStore(
  "Columns",
  () => engineGet("/api/v1/results/columns"),
  () => engineGetBytes("/api/v1/results/columns.csv"),
);

export const useFoundationsStore = createTableStore(
  "Foundations",
  () => engineGet("/api/v1/results/foundations"),
  () => engineGetBytes("/api/v1/results/foundations.csv"),
);
