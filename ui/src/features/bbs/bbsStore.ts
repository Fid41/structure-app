// The bar bending schedule (spec 25 step 3b): read from the engine while the Reports tab is
// shown and again when the project, its model revision, its results or the filter change;
// latest answer only. The filter (storeys, member types) and the schedule and drawing refs
// last for the session. The engine refuses a schedule with an undesigned member inside the
// filter; its reason is shown on the page. CSV and PDF are built by the engine.
import { create } from "zustand";
import { enginePostPdf, engineGetBytes, engineGetQuery } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { saveCsvFile } from "../files/bridge";

export type Schedule = components["schemas"]["BbsOut"];
export type MemberType = components["schemas"]["BbsRowOut"]["member_type"];
export type SheetHeader = components["schemas"]["SheetHeaderIn"];
export const MEMBER_TYPES: readonly (readonly [MemberType, string])[] = [
  ["beam", "Beams"],
  ["slab", "Slabs"],
  ["column", "Columns"],
  ["foundation", "Foundations"],
];

/** null: no filter (every storey / every member type). */
export interface Filter {
  storeys: string[] | null;
  types: MemberType[] | null;
}

interface BbsState {
  filter: Filter;
  refs: { schedule_ref: string; drawing_ref: string };
  key: string | null;
  schedule: Schedule | null;
  refused: string | null; // the engine's reason (e.g. an undesigned member in the filter)
  load: (key: string) => void;
  setFilter: (filter: Filter) => void;
  setRefs: (refs: BbsState["refs"]) => void;
  exportCsv: (fileName: string) => Promise<string | null>;
  pdf: (header: SheetHeader) => Promise<Uint8Array>;
  reset: () => void;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

export function query(filter: Filter): URLSearchParams {
  const q = new URLSearchParams();
  for (const s of filter.storeys ?? []) q.append("storey", s);
  for (const t of filter.types ?? []) q.append("member_type", t);
  return q;
}

const NO_FILTER: Filter = { storeys: null, types: null };

export const useBbsStore = create<BbsState>((set, get) => ({
  filter: NO_FILTER,
  refs: { schedule_ref: "", drawing_ref: "" },
  key: null,
  schedule: null,
  refused: null,
  load: (key) => {
    const full = `${key}|${query(get().filter).toString()}`;
    if (get().key === full) return;
    set({ key: full });
    engineGetQuery("/api/v1/results/bbs", query(get().filter)).then(
      (schedule) => {
        if (get().key === full) set({ schedule, refused: null });
      },
      (error: unknown) => {
        if (get().key === full) set({ schedule: null, refused: message(error) });
      },
    );
  },
  setFilter: (filter) => set({ filter }),
  setRefs: (refs) => set({ refs }),
  exportCsv: async (fileName) => {
    try {
      const bytes = await engineGetBytes("/api/v1/results/bbs.csv", query(get().filter));
      const result = await saveCsvFile(fileName, bytes);
      return result.saved ? result.path : null;
    } catch (error) {
      useErrorStore.getState().report("Bar schedule", message(error));
      return null;
    }
  },
  pdf: (header) => {
    const { filter, refs } = get();
    return enginePostPdf("/api/v1/results/bbs.pdf", {
      header: { ...header, ...refs },
      storey_ids: filter.storeys,
      member_types: filter.types,
    });
  },
  reset: () => set({ key: null, schedule: null, refused: null, filter: NO_FILTER }),
}));
