// Grids and storeys of the open project, as the engine's view (spec 09 step 2b). Every
// edit is one engine request; the engine's response replaces the view and the project.
// Failures go to the Errors panel; the edited field then shows the saved value again.
import { create } from "zustand";
import {
  engineDelete,
  engineGet,
  enginePost,
  enginePostAt,
  enginePut,
  type PostBody,
} from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useProjectStore } from "../project/projectStore";
import type { Axis, GridBody } from "./gridBodies";

type Schemas = components["schemas"];
export type ModelView = Schemas["ModelView"];
export type StoreyView = ModelView["storeys"][number];
type ModelResponse = Schemas["ModelResponse"];
type CommandResponse = Schemas["CommandResponse"];
export type DeletePreview = NonNullable<CommandResponse["preview"]>;
export type CopyReport = NonNullable<CommandResponse["copy_report"]>;
export type PresetPreview = NonNullable<CommandResponse["preset_preview"]>;
/** An editing command (spec 10): the body of POST /api/v1/commands. */
export type Command = PostBody<"/api/v1/commands">;
export type AddLines =
  | { axis: Axis; text: string }
  | { axis: Axis; spacing: number; label?: string }
  | { axis: Axis; label?: string }; // the first line of an empty axis, at the origin

const SOURCE = "Grids & storeys";
const EDITOR_SOURCE = "Editor";
const UNDERLAY_SOURCE = "Underlay";
type Source = typeof SOURCE | typeof EDITOR_SOURCE | typeof UNDERLAY_SOURCE;

interface GridsStoreysState {
  view: ModelView | null;
  /** Explorer expanded keys sent but not yet answered (shown at once; unit 3.5d). */
  pendingExpanded: string[] | null;
  load: () => Promise<void>;
  /** Read the model view and project again (after an analysis job stored results), in the
   * edit queue so it follows any edit already sent. */
  refresh: () => Promise<boolean>;
  clear: () => void;
  addGrid: (gridType: "orthogonal" | "skewed") => Promise<boolean>;
  updateGrid: (gridId: string, body: GridBody) => Promise<boolean>;
  deleteGrid: (gridId: string) => Promise<boolean>;
  /** Model tree eye toggle: a view setting saved with the project (unit 3.5c). */
  setGridVisible: (gridId: string, visible: boolean) => Promise<boolean>;
  /** Save the model explorer's expanded nodes (a view setting; unit 3.5d). */
  setTreeExpanded: (expanded: string[]) => Promise<boolean>;
  addLines: (gridId: string, lines: AddLines) => Promise<boolean>;
  addStorey: (name: string, height: number) => Promise<boolean>;
  updateStorey: (storeyId: string, name: string, height: number) => Promise<boolean>;
  deleteStorey: (storeyId: string) => Promise<boolean>;
  orderStoreys: (ids: string[]) => Promise<boolean>;
  setBaseLevel: (base_level_m: number) => Promise<boolean>;
  /** An editing command (place, rotate, ...); undoable in the engine. */
  command: (body: Command) => Promise<boolean>;
  undo: () => Promise<boolean>;
  redo: () => Promise<boolean>;
  /** What deleting `ids` would remove (a dry run: nothing changes); null on a refusal. */
  previewDelete: (ids: string[]) => Promise<DeletePreview | null>;
  /** What reapplying a load preset would replace (spec 14 step 2b; a dry run). */
  previewReapply: (presetId: string) => Promise<PresetPreview | null>;
  /** Copy storey (spec 10 step 5): the engine's report; with `dryRun` nothing changes. */
  copyStorey: (source: string, targets: string[], dryRun: boolean) => Promise<CopyReport | null>;
  /** An underlay import, edit, view change or removal (spec 11 step 2b), in the queue. */
  underlay: (request: () => Promise<ModelResponse>) => Promise<boolean>;
}

// A new skewed grid needs a non-zero angle (engine rule 0° < |angle| < 90°); the engineer
// edits it straight away. A starting value, not a design value.
export const NEW_SKEWED_ANGLE_deg = 30;

// Edits run one after another, so each is applied to the result of the one before.
let queue: Promise<unknown> = Promise.resolve();

export const useGridsStoreysStore = create<GridsStoreysState>()((set, get) => {
  function show(response: ModelResponse | CommandResponse, source: Source): void {
    const { view, path, project, code_label, history } = response;
    set({ view });
    const notice = useProjectStore.getState().opened?.notice ?? null;
    useProjectStore.setState({ opened: { path, project, code_label, history, notice } });
    useErrorStore.getState().clearSource(source);
  }

  function edit(
    request: () => Promise<ModelResponse | CommandResponse>,
    source: Source = SOURCE,
  ): Promise<boolean> {
    const next = queue.then(async () => {
      try {
        show(await request(), source);
        return true;
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        useErrorStore.getState().report(source, message);
        return false;
      }
    });
    queue = next;
    return next;
  }

  return {
    view: null,
    pendingExpanded: null,
    load: async () => {
      try {
        const response = await engineGet("/api/v1/project/grids-storeys");
        set({ view: response.view });
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        useErrorStore.getState().report(SOURCE, message);
      }
    },
    refresh: () => edit(() => engineGet("/api/v1/project/grids-storeys")),
    clear: () => set({ view: null, pendingExpanded: null }),
    addGrid: (gridType) =>
      edit(() =>
        enginePost("/api/v1/project/grids", {
          grid_type: gridType,
          origin_x: 0,
          origin_y: 0,
          angle_deg: gridType === "skewed" ? NEW_SKEWED_ANGLE_deg : 0,
          lines: [],
        }),
      ),
    updateGrid: (gridId, body) =>
      edit(() => enginePut("/api/v1/project/grids/{grid_id}", { grid_id: gridId }, body)),
    deleteGrid: (gridId) =>
      edit(() => engineDelete("/api/v1/project/grids/{grid_id}", { grid_id: gridId })),
    setGridVisible: (gridId, visible) =>
      edit(() =>
        enginePostAt(
          "/api/v1/project/grids/{grid_id}/visibility",
          { grid_id: gridId },
          { visible },
        ),
      ),
    setTreeExpanded: async (expanded) => {
      // Shown at once; the engine's answer (or, on a refusal, its last state) replaces it.
      set({ pendingExpanded: expanded });
      const saved = await edit(() => enginePost("/api/v1/project/view/tree", { expanded }));
      if (get().pendingExpanded === expanded) set({ pendingExpanded: null });
      return saved;
    },
    addLines: (gridId, lines) =>
      edit(() => enginePostAt("/api/v1/project/grids/{grid_id}/lines", { grid_id: gridId }, lines)),
    addStorey: (name, height) =>
      edit(() => enginePost("/api/v1/project/storeys", { name, height })),
    updateStorey: (storeyId, name, height) =>
      edit(() =>
        enginePut("/api/v1/project/storeys/{storey_id}", { storey_id: storeyId }, { name, height }),
      ),
    deleteStorey: (storeyId) =>
      edit(() => engineDelete("/api/v1/project/storeys/{storey_id}", { storey_id: storeyId })),
    orderStoreys: (ids) => edit(() => enginePost("/api/v1/project/storeys/order", { ids })),
    setBaseLevel: (base_level_m) =>
      edit(() => enginePost("/api/v1/project/storeys/base-level", { base_level_m })),
    command: (body) => edit(() => enginePost("/api/v1/commands", body), EDITOR_SOURCE),
    previewDelete: async (ids) => {
      let preview: DeletePreview | null = null;
      const ok = await edit(async () => {
        const response = await enginePost("/api/v1/commands", {
          type: "delete_elements",
          ids,
          dry_run: true,
        });
        preview = response.preview ?? null;
        return response;
      }, EDITOR_SOURCE);
      return ok ? preview : null;
    },
    previewReapply: async (presetId) => {
      let preview: PresetPreview | null = null;
      const ok = await edit(async () => {
        const response = await enginePost("/api/v1/commands", {
          type: "reapply_preset",
          id: presetId,
          dry_run: true,
        });
        preview = response.preset_preview ?? null;
        return response;
      }, EDITOR_SOURCE);
      return ok ? preview : null;
    },
    copyStorey: async (source, targets, dryRun) => {
      let report: CopyReport | null = null;
      const ok = await edit(async () => {
        const response = await enginePost("/api/v1/commands", {
          type: "copy_storey",
          source,
          targets,
          dry_run: dryRun,
        });
        report = response.copy_report ?? null;
        return response;
      }, EDITOR_SOURCE);
      return ok ? report : null;
    },
    underlay: (request) => edit(request, UNDERLAY_SOURCE),
    undo: () => edit(() => enginePost("/api/v1/undo"), EDITOR_SOURCE),
    redo: () => edit(() => enginePost("/api/v1/redo"), EDITOR_SOURCE),
  };
});
