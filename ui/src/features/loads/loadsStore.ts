// The Loads tab's data (spec 14 step 2): the engine's loads list and combinations, read while
// the Loads tab is shown and again after every model edit (the engine's model revision);
// cleared on close. Load commands go through the ordered edit queue (undoable in the
// engine). No value is computed here: every number shown is the engine's.
import { useEffect } from "react";
import { create } from "zustand";
import { engineGet } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore } from "../shell/layoutStore";

export type LoadsList = components["schemas"]["LoadsResponse"];
export type Combinations = components["schemas"]["LoadCombinationsResponse"];
export type LoadOut = components["schemas"]["LoadOut"];
export type LoadKind = "area" | "line" | "point";
type Command = Parameters<ReturnType<typeof useGridsStoreysStore.getState>["command"]>[0];

export type LoadsDialog = null | "types" | "library" | "combinations" | LoadKind;

interface LoadsState {
  loads: LoadsList | null;
  combinations: Combinations | null;
  /** The model revision the data was read at. */
  revision: string | null;
  dialog: LoadsDialog;
  setDialog: (dialog: LoadsDialog) => void;
  refresh: (revision: string) => Promise<void>;
  command: (body: Command) => Promise<boolean>;
  clear: () => void;
}

const SOURCE = "Loads";
let ticket = 0; // only the latest answer is kept

export const useLoadsStore = create<LoadsState>()((set) => ({
  loads: null,
  combinations: null,
  revision: null,
  dialog: null,
  setDialog: (dialog) => set({ dialog }),
  refresh: async (revision) => {
    const mine = ++ticket;
    try {
      const loads = await engineGet("/api/v1/project/loads");
      const combinations = await engineGet("/api/v1/project/loads/combinations");
      if (mine !== ticket) return;
      set({ loads, combinations, revision });
      useErrorStore.getState().clearSource(SOURCE);
    } catch (error) {
      if (mine !== ticket) return;
      useErrorStore
        .getState()
        .report(SOURCE, error instanceof Error ? error.message : String(error));
    }
  },
  command: async (body) => {
    const ok = await useGridsStoreysStore.getState().command(body);
    return ok;
  },
  clear: () => {
    ticket += 1;
    set({ loads: null, combinations: null, revision: null, dialog: null });
  },
}));

/** Keeps the loads data current while the Loads tab is shown (AppShell). */
export function useLoadsSync(): void {
  const path = useProjectStore((s) => s.opened?.path ?? null);
  const revision = useProjectStore((s) => s.opened?.history.model_revision ?? null);
  const onLoads = useLayoutStore((s) => s.mainView === "loads");
  useEffect(() => {
    if (path === null) {
      useLoadsStore.getState().clear();
      return;
    }
    if (!onLoads || revision === null) return;
    const key = `${path}#${String(revision)}`;
    if (useLoadsStore.getState().revision !== key) void useLoadsStore.getState().refresh(key);
  }, [path, revision, onLoads]);
}

/** The loads on one element, in the engine's order. */
export function loadsOn(list: LoadsList | null, elementId: string): LoadOut[] {
  return list === null ? [] : list.loads.filter((l) => l.target_id === elementId);
}
