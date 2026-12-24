// Picking in the 3D view (spec 13 step 2), pure so it is tested without WebGL: the element of
// the triangle hit, a click (≤ 4 px of pointer travel, so an orbit drag never selects), the
// selection (one store with the plan, so the Properties / Calculations dock opens as from 2D;
// Shift adds or removes), the storey from the hit point's height (founder), and the hover
// label with the status glyph and word.
import { STATUS_TEXT } from "../../components/status";
import { CLICK_SLOP_px } from "../canvas/usePanZoom";
import { useEditorStore } from "../editor/editorStore";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { selectionKey, useSelectionStore } from "../selection/selectionStore";
import type { MergedMesh } from "./meshBuilder";
import { storeyAt, type Prism, type PrismKind } from "./sceneGeometry";
import { showMemberTab } from "../ribbon/contextualTab";

const KIND_NAMES: Record<PrismKind, string> = {
  column: "Column",
  beam: "Beam",
  slab: "Slab",
  wall: "Wall",
  foundation: "Foundation",
};

export function elementAt(mesh: MergedMesh, faceIndex: number | null | undefined): string | null {
  return faceIndex === undefined || faceIndex === null
    ? null
    : (mesh.triangleElement[faceIndex] ?? null);
}

export function isClick(down: { x: number; y: number } | null, up: { x: number; y: number }) {
  return down !== null && Math.hypot(up.x - down.x, up.y - down.y) <= CLICK_SLOP_px;
}

/** A click on an element at height z (or on nothing): the selection and the current storey. */
export function applyPick(
  view: ModelView,
  hit: { prism: Prism; z_mm: number } | null,
  shift: boolean,
): void {
  const selection = useSelectionStore.getState();
  if (hit === null) {
    if (!shift) selection.clear();
    return;
  }
  const storey = storeyAt(view, hit.prism, hit.z_mm);
  if (storey !== null) useEditorStore.getState().setCurrentStorey(storey);
  const key = selectionKey("element", hit.prism.id);
  showMemberTab(hit.prism.id); // the contextual tab (spec 28)
  if (!shift) {
    selection.select([key]);
    return;
  }
  const keys = selection.selectedIds;
  selection.select(keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key]);
}

export function hoverText(prism: Pick<Prism, "id" | "kind" | "status">): string {
  const { glyph, label } = STATUS_TEXT[prism.status];
  return `${prism.id} · ${KIND_NAMES[prism.kind]} · ${glyph} ${label}`;
}

export const kindName = (kind: PrismKind) => KIND_NAMES[kind];
