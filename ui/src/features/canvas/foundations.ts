// Foundation tool helpers (spec 10 step 4b). Pure functions over the engine view: which
// storey foundations are placed on, which columns are still free, the soil to link, and
// the status texts. The engine checks every rule (support kinds, counts, one foundation
// per support); nothing here decides what is valid.
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { insideOutline, type StoreyPlans } from "./placement";
import type { WorldPoint } from "./transform";

export type FoundationPlan = ModelView["foundations"][number];
export type SoilView = ModelView["soils"][number];

export const NO_SOIL_HINT = "Add a soil profile first (Soils)";
export const CHOOSE_SOIL_HINT = "Choose a soil profile";
export const FOUNDATION_START_HINT = "Click columns or walls, or Ctrl+A for the free columns";
export const ALL_TAKEN_NOTICE = "All columns have foundations";

/** "Foundations are placed on the lowest storey (Ground)". */
export const lowestStoreyHint = (name: string) =>
  `Foundations are placed on the lowest storey (${name})`;

/** The lowest storey (the engine stores storeys lowest first), or null. */
export function lowestStorey(view: ModelView | null): { id: string; name: string } | null {
  return view?.storeys[0] ?? null;
}

/** Ctrl+A in the Foundation tool (founder): the columns on the lowest storey that have no
 * foundation yet, and how many already have one. */
export function freeColumns(view: ModelView | null): { free: string[]; taken: number } {
  const lowest = lowestStorey(view);
  if (view === null || lowest === null) return { free: [], taken: 0 };
  const supported = new Set(view.foundations.flatMap((f) => f.supports));
  const columns = view.columns.filter((c) => c.storey_ids.includes(lowest.id));
  const free = columns.filter((c) => !supported.has(c.id)).map((c) => c.id);
  return { free, taken: columns.length - free.length };
}

/** "9 columns selected (3 already have foundations)", or "All columns have foundations". */
export function selectAllNotice(free: number, taken: number): string {
  if (free === 0) return ALL_TAKEN_NOTICE;
  const picked = `${String(free)} column${free === 1 ? "" : "s"} selected`;
  if (taken === 0) return picked;
  const have = taken === 1 ? "already has a foundation" : "already have foundations";
  return `${picked} (${String(taken)} ${have})`;
}

/** The soil to link: the one chosen while it exists, else the only soil, else none. */
export function soilChoice(soils: readonly SoilView[], chosen: string | null): string | null {
  if (chosen !== null && soils.some((s) => s.id === chosen)) return chosen;
  return soils.length === 1 ? (soils[0]?.id ?? null) : null;
}

/** Why Place foundation is unavailable, or null when it can run. One source for the button's
 * reason and the status line: off the lowest storey, no soil, nothing picked, no soil
 * chosen among several. */
export function placeBlocker(
  view: ModelView | null,
  shownStoreyId: string | null,
  chosenSoil: string | null,
  supports: readonly string[],
): string | null {
  const lowest = lowestStorey(view);
  if (view === null || lowest === null || shownStoreyId !== lowest.id)
    return lowestStoreyHint(lowest?.name ?? "");
  if (view.soils.length === 0) return NO_SOIL_HINT;
  if (supports.length === 0) return FOUNDATION_START_HINT;
  if (soilChoice(view.soils, chosenSoil) === null) return CHOOSE_SOIL_HINT;
  return null;
}

/** The selected columns and walls that stand on the lowest storey, in selection order: the
 * Foundation tool starts with them picked. */
export function pickableSelection(
  view: ModelView | null,
  selectedKeys: readonly string[],
): string[] {
  const lowest = lowestStorey(view);
  if (view === null || lowest === null) return [];
  const standing = new Set(
    [...view.columns, ...view.walls]
      .filter((e) => e.storey_ids.includes(lowest.id))
      .map((e) => e.id),
  );
  return selectedKeys
    .filter((k) => k.startsWith("element:"))
    .map((k) => k.slice("element:".length))
    .filter((id) => standing.has(id));
}

/** The column or wall under `p` (columns on top), for the Foundation tool. */
export function supportAt(p: WorldPoint, plans: StoreyPlans): string | null {
  for (const c of [...plans.columns].reverse()) if (insideOutline(p, c.outline)) return c.id;
  for (const w of [...plans.walls].reverse())
    if (w.outlines.some((outline) => insideOutline(p, outline))) return w.id;
  return null;
}

/** `ids` with `id` added at the end, or taken out if it was there. */
export function toggled(ids: readonly string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id];
}

/** "F1 pad (not sized)": the engine's label, type and note. */
export function foundationLabel(label: string, f: FoundationPlan): string {
  return `${label} ${f.type_text} (${f.note_text})`;
}
