// Plan underlay geometry (spec 11 step 3a): each drawing's display geometry is fetched once
// and prepared once (one Path2D per layer, the vertex index), then kept for the session of
// the open project. Cleared when the project changes. Failures go to the Errors panel.
import { useEffect } from "react";
import { create } from "zustand";
import { engineGetAt } from "../../api/client";
import { useErrorStore } from "../errors/errorStore";
import { prepareGeometry, type PathFactory, type PreparedGeometry } from "./geometry";

type Entry = PreparedGeometry | "loading" | "failed";

interface PlanGeometryState {
  drawings: Record<string, Entry>;
  load: (drawingId: string) => Promise<void>;
}

let generation = 0; // a project change drops answers to older requests
let pathFactory: PathFactory | undefined; // tests inject one (jsdom has no Path2D)

export const usePlanGeometryStore = create<PlanGeometryState>()((set, get) => ({
  drawings: {},
  load: async (drawingId) => {
    if (get().drawings[drawingId] !== undefined) return;
    const ticket = generation;
    set((s) => ({ drawings: { ...s.drawings, [drawingId]: "loading" } }));
    let entry: Entry;
    try {
      const geometry = await engineGetAt(
        "/api/v1/project/underlays/drawings/{drawing_id}/geometry",
        { drawing_id: drawingId },
      );
      entry = prepareGeometry(geometry, pathFactory);
    } catch (error) {
      useErrorStore
        .getState()
        .report("Underlay", error instanceof Error ? error.message : String(error));
      entry = "failed";
    }
    if (ticket === generation) set((s) => ({ drawings: { ...s.drawings, [drawingId]: entry } }));
  },
}));

/** The prepared geometry of a drawing, loading it on first use; null until it is ready. */
export function useDrawingGeometry(drawingId: string | null): PreparedGeometry | null {
  const entry = usePlanGeometryStore((s) =>
    drawingId === null ? undefined : s.drawings[drawingId],
  );
  useEffect(() => {
    if (drawingId !== null) void usePlanGeometryStore.getState().load(drawingId);
  }, [drawingId]);
  return entry === undefined || typeof entry === "string" ? null : entry;
}

export function resetPlanGeometry(): void {
  generation += 1;
  usePlanGeometryStore.setState({ drawings: {} });
}

/** Tests only: the Path2D factory used when preparing geometry. */
export function setPlanPathFactory(factory: PathFactory | undefined): void {
  pathFactory = factory;
}
