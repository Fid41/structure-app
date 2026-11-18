// Rows of the model tree (unit 3.5c), flattened in display order so the keyboard can move
// through them. Every label, count and text comes from the engine view; this only orders
// and nests them. Row keys of grids and storeys are their selection keys ("grid:G1").
import type { GridsStoreysView } from "../grids-storeys/gridsStoreysStore";
import { shownStoreyId } from "../editor/editorStore";
import { selectionKey } from "../selection/selectionStore";

type GridView = GridsStoreysView["grids"][number];
type Counts = GridsStoreysView["storeys"][number]["element_counts"];

export type SectionId = "grids" | "storeys" | "elements" | "foundations";

interface RowBase {
  key: string;
  level: number; // 1 = section
  parent: string | null;
  label: string;
  /** Position among its siblings (1-based) and their number, for assistive technology. */
  posinset: number;
  setsize: number;
}

export interface SectionRow extends RowBase {
  kind: "section";
  section: SectionId;
  count: number | null;
  detail: string | null; // the elements section names the current storey
  expandable: boolean;
  expanded: boolean;
}

export interface GridRow extends RowBase {
  kind: "grid";
  gridId: string;
  visible: boolean;
  extent: GridView["extent"];
}

export interface StoreyRow extends RowBase {
  kind: "storey";
  storeyId: string;
  levelText: string;
  current: boolean;
}

export interface CategoryRow extends RowBase {
  kind: "category";
  count: number;
}

export type TreeRow = SectionRow | GridRow | StoreyRow | CategoryRow;

export const sectionKey = (section: SectionId) => `section:${section}`;

const CATEGORIES: readonly { key: keyof Counts; label: string }[] = [
  { key: "columns", label: "Columns" },
  { key: "beams", label: "Beams" },
  { key: "slabs", label: "Slabs" },
  { key: "walls", label: "Walls" },
];
const NO_COUNTS: Counts = { columns: 0, beams: 0, slabs: 0, walls: 0 };

type Child =
  | Omit<GridRow, "posinset" | "setsize">
  | Omit<StoreyRow, "posinset" | "setsize">
  | Omit<CategoryRow, "posinset" | "setsize">;

/**
 * The visible rows: sections Grids · Storeys (top-down) · Elements (current storey's
 * categories) · Foundations (project-wide, founder). `collapsed` holds section keys.
 */
export function treeRows(
  view: GridsStoreysView | null,
  currentStoreyId: string | null,
  collapsed: ReadonlySet<string>,
): TreeRow[] {
  if (view === null) return [];
  const shownId = shownStoreyId(currentStoreyId, view.storeys);
  const shown = view.storeys.find((s) => s.id === shownId) ?? null;
  const counts = shown?.element_counts ?? NO_COUNTS;

  const sections: {
    section: SectionId;
    label: string;
    count: number | null;
    detail: string | null;
    children: Child[];
  }[] = [
    {
      section: "grids",
      label: "Grids",
      count: view.grids.length,
      detail: null,
      children: view.grids.map((grid) => ({
        kind: "grid",
        key: selectionKey("grid", grid.id),
        level: 2,
        parent: sectionKey("grids"),
        label: grid.tree_text,
        gridId: grid.id,
        visible: grid.visible,
        extent: grid.extent,
      })),
    },
    {
      section: "storeys",
      label: "Storeys",
      count: view.storeys.length,
      detail: null,
      // Stored lowest first; the tree reads top-down like a section through the building.
      children: [...view.storeys].reverse().map((storey) => ({
        kind: "storey",
        key: selectionKey("storey", storey.id),
        level: 2,
        parent: sectionKey("storeys"),
        label: storey.name,
        storeyId: storey.id,
        levelText: storey.level_text,
        current: storey.id === shownId,
      })),
    },
    {
      section: "elements",
      label: "Elements",
      count: null,
      detail: shown?.name ?? null,
      children: CATEGORIES.map(({ key, label }) => ({
        kind: "category",
        key: `category:${key}`,
        level: 2,
        parent: sectionKey("elements"),
        label,
        count: counts[key],
      })),
    },
    {
      section: "foundations",
      label: "Foundations",
      count: view.foundation_count,
      detail: null,
      children: [],
    },
  ];

  const rows: TreeRow[] = [];
  sections.forEach(({ section, label, count, detail, children }, i) => {
    const key = sectionKey(section);
    const expandable = children.length > 0;
    const expanded = expandable && !collapsed.has(key);
    rows.push({
      kind: "section",
      key,
      level: 1,
      parent: null,
      label,
      section,
      count,
      detail,
      expandable,
      expanded,
      posinset: i + 1,
      setsize: sections.length,
    });
    if (expanded) {
      children.forEach((child, j) => {
        rows.push({ ...child, posinset: j + 1, setsize: children.length } as TreeRow);
      });
    }
  });
  return rows;
}
