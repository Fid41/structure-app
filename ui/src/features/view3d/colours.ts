// Colours of the 3D view (spec 13 step 2), display only: by status (the status tokens) or by
// element type (five greys, theme tokens), with hover as a lighter tint and the selection in
// the accent colour (selection wins). Status is never colour alone: the legend and the hover
// label give the glyph and the word. Repainting writes only the given elements' vertex
// ranges in the merged meshes, so hover and selection never rebuild the scene.
import type { ElementStatus } from "../../components/status";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import type { MergedMesh, Rgb } from "./meshBuilder";
import type { Prism, PrismKind } from "./sceneGeometry";

export type ColourMode = "status" | "type";

export interface Palette {
  status: Record<ElementStatus, Rgb>;
  type: Record<PrismKind, Rgb>;
  accent: Rgb;
}

/** How far a hovered element is lightened towards white. */
export const HOVER_TINT = 0.35;

export function baseColour(
  prism: Pick<Prism, "kind" | "status">,
  mode: ColourMode,
  palette: Palette,
): Rgb {
  return mode === "status" ? palette.status[prism.status] : palette.type[prism.kind];
}

export function lookOf(
  base: Rgb,
  state: { hovered: boolean; selected: boolean },
  palette: Palette,
): Rgb {
  if (state.selected) return palette.accent;
  if (!state.hovered) return base;
  const [r, g, b] = base;
  return [r + (1 - r) * HOVER_TINT, g + (1 - g) * HOVER_TINT, b + (1 - b) * HOVER_TINT];
}

/** Write `colour` into every vertex of the element's faces in its mesh. */
export function paint(mesh: MergedMesh, id: string, colour: Rgb): void {
  const ranges = mesh.ranges.get(id);
  if (!ranges) return;
  const attribute = mesh.geometry.getAttribute("color");
  const array = attribute.array as Float32Array;
  for (const [start, count] of ranges)
    for (let v = start; v < start + count; v++) array.set(colour, v * 3);
  attribute.needsUpdate = true;
}

/** The mesh holding each element. */
export function owners(meshes: readonly MergedMesh[]): Map<string, MergedMesh> {
  const map = new Map<string, MergedMesh>();
  for (const m of meshes) for (const id of m.ranges.keys()) map.set(id, m);
  return map;
}

/** The colour mode shown (spec 13 step 3, founder): the user's choice, else Status once any
 * element of the model has a design status, else Type (an undesigned model is all grey by
 * status). */
export function effectiveColourMode(
  choice: ColourMode | null,
  view: Pick<ModelView, "columns" | "beams" | "slabs" | "walls" | "foundations"> | null,
): ColourMode {
  if (choice !== null) return choice;
  if (view === null) return "type";
  const all = [view.columns, view.beams, view.slabs, view.walls, view.foundations];
  return all.some((list) => list.some((e) => e.status !== "not_designed")) ? "status" : "type";
}
