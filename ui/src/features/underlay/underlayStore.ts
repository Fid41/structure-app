// The underlay import dialog's state (spec 11 step 2b): the inspect job (polled while it
// runs), the drawing's preview geometry and the dialog mode. Closing the dialog cancels a
// running or waiting job and lets a held drawing go. Errors go to the Errors panel.
import { create } from "zustand";
import { engineDelete, engineGetAt, enginePost, enginePostAt, enginePut } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { chooseUnderlayDrawing } from "./bridge";
import { prepareGeometry, type PreparedGeometry } from "./geometry";

type Job = components["schemas"]["InspectJobOut"];
export type Units = "mm" | "cm" | "m";
export type ImportBody = components["schemas"]["ImportUnderlayRequest"];
export type EditBody = components["schemas"]["EditUnderlayRequest"];
export type ViewBody = components["schemas"]["UnderlayViewRequest"];
export type UnderlayDialogMode =
  { kind: "import" } | { kind: "edit"; underlayId: string; drawingId: string };

export const POLL_ms = 250;
const SOURCE = "Underlay";
const WAITING = new Set<Job["state"]>(["running", "needs_units"]);

interface UnderlayState {
  mode: UnderlayDialogMode | null;
  job: Job | null;
  /** Preview geometry and the key it belongs to (inspection or drawing id). */
  preview: { key: string; prepared: PreparedGeometry } | null;
  open: (mode: UnderlayDialogMode) => void;
  close: () => Promise<void>;
  chooseFile: () => Promise<void>;
  setUnits: (units: Units) => Promise<void>;
  cancelJob: () => Promise<void>;
  /** Model edits, in the ordered edit queue; the engine's reason goes to the Errors panel.
   * Import and remove close the dialog when they succeed (import lets the held drawing go). */
  importUnderlay: (body: ImportBody) => Promise<boolean>;
  editUnderlay: (underlayId: string, body: EditBody) => Promise<boolean>;
  /** Hidden layers or opacity: a view setting, saved but not in undo. */
  setView: (underlayId: string, body: ViewBody) => Promise<boolean>;
  removeUnderlay: (underlayId: string) => Promise<boolean>;
}

let generation = 0; // a closed dialog or a new file stops older polls

function report(error: unknown): void {
  useErrorStore.getState().report(SOURCE, error instanceof Error ? error.message : String(error));
}

const edit = (request: () => Promise<components["schemas"]["ModelResponse"]>) =>
  useGridsStoreysStore.getState().underlay(request);

export const useUnderlayStore = create<UnderlayState>()((set, get) => {
  function closed(): void {
    generation += 1;
    set({ mode: null, job: null, preview: null });
  }

  async function loadPreview(
    key: string,
    fetch: () => Promise<components["schemas"]["UnderlayGeometryOut"]>,
  ) {
    const ticket = generation;
    try {
      const geometry = await fetch();
      if (ticket === generation) set({ preview: { key, prepared: prepareGeometry(geometry) } });
    } catch (error) {
      report(error);
    }
  }

  async function follow(job: Job): Promise<void> {
    const ticket = generation;
    set({ job });
    let current = job;
    while (current.state === "running") {
      await new Promise((resolve) => setTimeout(resolve, POLL_ms));
      if (ticket !== generation) return;
      try {
        current = await engineGetAt("/api/v1/project/underlays/inspect/{job_id}", {
          job_id: job.job_id,
        });
      } catch (error) {
        report(error);
        return;
      }
      if (ticket !== generation) return;
      set({ job: current });
    }
    if (current.state === "failed" || current.state === "expired")
      report(current.error ?? "inspect failed");
    const inspection = current.inspection;
    if (current.state === "done" && inspection) {
      void loadPreview(inspection.inspection_id, () =>
        engineGetAt("/api/v1/project/underlays/inspections/{inspection_id}/geometry", {
          inspection_id: inspection.inspection_id,
        }),
      );
    }
  }

  return {
    mode: null,
    job: null,
    preview: null,
    open: (mode) => {
      generation += 1;
      set({ mode, job: null, preview: null });
      if (mode.kind === "edit") {
        void loadPreview(mode.drawingId, () =>
          engineGetAt("/api/v1/project/underlays/drawings/{drawing_id}/geometry", {
            drawing_id: mode.drawingId,
          }),
        );
      }
    },
    close: async () => {
      generation += 1;
      const job = get().job;
      set({ mode: null, job: null, preview: null });
      if (job !== null && (WAITING.has(job.state) || job.can_change_units)) {
        try {
          await enginePostAt(
            "/api/v1/project/underlays/inspect/{job_id}/cancel",
            { job_id: job.job_id },
            undefined as never,
          );
        } catch (error) {
          report(error);
        }
      }
    },
    chooseFile: async () => {
      try {
        const choice = await chooseUnderlayDrawing();
        if (!choice.chosen) return;
        generation += 1;
        set({ job: null, preview: null });
        const job = await enginePost("/api/v1/project/underlays/inspect", { path: choice.path });
        await follow(job);
      } catch (error) {
        report(error);
      }
    },
    setUnits: async (units) => {
      const job = get().job;
      if (job === null) return;
      try {
        generation += 1;
        set({ preview: null });
        const next = await enginePostAt(
          "/api/v1/project/underlays/inspect/{job_id}/units",
          { job_id: job.job_id },
          { units },
        );
        await follow(next);
      } catch (error) {
        report(error);
      }
    },
    importUnderlay: async (body) => {
      const ok = await edit(() => enginePost("/api/v1/project/underlays", body));
      if (ok) closed();
      return ok;
    },
    editUnderlay: (underlayId, body) =>
      edit(() =>
        enginePut("/api/v1/project/underlays/{underlay_id}", { underlay_id: underlayId }, body),
      ),
    setView: (underlayId, body) =>
      edit(() =>
        enginePostAt(
          "/api/v1/project/underlays/{underlay_id}/view",
          { underlay_id: underlayId },
          body,
        ),
      ),
    removeUnderlay: async (underlayId) => {
      const ok = await edit(() =>
        engineDelete("/api/v1/project/underlays/{underlay_id}", { underlay_id: underlayId }),
      );
      if (ok) closed();
      return ok;
    },
    cancelJob: async () => {
      const job = get().job;
      if (job === null) return;
      generation += 1;
      try {
        const cancelled = await enginePostAt(
          "/api/v1/project/underlays/inspect/{job_id}/cancel",
          { job_id: job.job_id },
          undefined as never,
        );
        set({ job: cancelled, preview: null });
      } catch (error) {
        report(error);
      }
    },
  };
});

export function resetUnderlayStore(): void {
  generation += 1;
  useUnderlayStore.setState({ mode: null, job: null, preview: null });
}
