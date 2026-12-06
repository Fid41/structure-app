// Which selected elements a load command applies to (spec 14 step 2a), from the engine view:
// area loads on slabs, line loads on beams or along the free edge of cantilever slabs
// (parapet, railing; spec 19 step 3a-2), point loads on exactly one beam or column (a
// column load is applied at one of the storeys it spans). Selection only; the engine checks.
import type { components } from "../../api/generated/schema";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import type { LoadKind } from "./loadsStore";

export type LoadTypeId = components["schemas"]["LoadTypeOut"]["id"];

export interface LoadTargets {
  ids: string[];
  pointOnColumn: boolean;
  /** For a column point load: the storeys the column spans, lowest first. */
  columnStoreys: { id: string; name: string }[];
}

/** The ids the command goes to, or null with nothing suitable selected. */
export function targetsFor(
  view: ModelView,
  selected: string[],
  kind: LoadKind,
): LoadTargets | null {
  const slabs = new Set(view.slabs.map((s) => s.id));
  const beams = new Set(view.beams.map((b) => b.id));
  const cantilevers = new Set(view.slabs.filter((s) => s.is_cantilever).map((s) => s.id));
  const columns = new Map(view.columns.map((c) => [c.id, c]));
  if (kind === "area") {
    const ids = selected.filter((id) => slabs.has(id));
    return ids.length > 0 ? { ids, pointOnColumn: false, columnStoreys: [] } : null;
  }
  if (kind === "line") {
    const ids = selected.filter((id) => beams.has(id) || cantilevers.has(id));
    return ids.length > 0 ? { ids, pointOnColumn: false, columnStoreys: [] } : null;
  }
  const [only] = selected;
  if (selected.length !== 1 || only === undefined) return null;
  const column = columns.get(only);
  if (column)
    return {
      ids: [only],
      pointOnColumn: true,
      columnStoreys: view.storeys
        .filter((s) => column.storey_ids.includes(s.id))
        .map((s) => ({ id: s.id, name: s.name })),
    };
  return beams.has(only) ? { ids: [only], pointOnColumn: false, columnStoreys: [] } : null;
}

/** Why the ribbon command is unavailable, or null when it can run. */
export const SELECT_REASON: Record<LoadKind, string> = {
  area: "Select slabs on the plan",
  line: "Select beams or cantilever slabs on the plan",
  point: "Select one beam or column on the plan",
};
