// The engine's model explorer tree (unit 3.5d) flattened into the rows on screen, in order,
// so the keyboard can move through them. Nothing is labelled, counted or sorted here: every
// node, label, detail and count is the engine's; this only walks the expanded nodes.
import type { components } from "../../api/generated/schema";

export type TreeNode = components["schemas"]["TreeNodeOut"];

export interface FlatRow {
  node: TreeNode;
  /** 1 = the root. */
  level: number;
  parentKey: string | null;
  /** Position among its siblings (1-based) and their number, for assistive technology. */
  posinset: number;
  setsize: number;
  expandable: boolean;
  expanded: boolean;
}

export function flattenTree(root: TreeNode | null, expanded: ReadonlySet<string>): FlatRow[] {
  const rows: FlatRow[] = [];
  const walk = (
    node: TreeNode,
    level: number,
    parentKey: string | null,
    pos: number,
    size: number,
  ) => {
    const expandable = node.children.length > 0;
    const isExpanded = expandable && expanded.has(node.key);
    rows.push({
      node,
      level,
      parentKey,
      posinset: pos,
      setsize: size,
      expandable,
      expanded: isExpanded,
    });
    if (!isExpanded) return;
    node.children.forEach((child, i) =>
      walk(child, level + 1, node.key, i + 1, node.children.length),
    );
  };
  if (root !== null) walk(root, 1, null, 1, 1);
  return rows;
}

/** The expanded keys after toggling `key` (order kept; new keys appended). */
export function toggled(expanded: readonly string[], key: string, open?: boolean): string[] {
  const isOpen = expanded.includes(key);
  const want = open ?? !isOpen;
  if (want === isOpen) return [...expanded];
  return want ? [...expanded, key] : expanded.filter((k) => k !== key);
}
