// Model explorer (unit 3.5d), VS Code style. The engine builds the tree (root project →
// Grids → grids → X/Y lines → lines; Storeys → storeys → Columns/Beams/Slabs/Walls → ids;
// Foundations → Soil profiles / Pads / Strips / Combined → ids) and saves which nodes are
// expanded; this only renders and reacts. Chevron: expand only. Label: folders expand (VS
// Code); grids select + zoom; lines select; storeys become current; elements switch to their
// storey, then select; soils select and open the Soils tab; an underlay makes its storey
// current (eye: show or hide). Double-click or Enter on a grid opens it in the Grids tab, on
// an underlay its Underlay dialog. Keyboard: ↑ ↓ Home End, → expand / first
// child, ← collapse / parent, Space select, Enter open, V show or hide the focused grid or
// underlay.
import type { LucideIcon } from "lucide-react";
import {
  Boxes,
  BrickWall,
  Building2,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  Columns3,
  Eye,
  EyeOff,
  FileImage,
  Grid2x2,
  Grid3x3,
  Layers,
  Layers2,
  Minus,
  Mountain,
  RectangleEllipsis,
  RectangleHorizontal,
  Rows3,
  Square,
  SquareDashed,
} from "lucide-react";
import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { IconButton } from "../../components/IconButton";
import { useCanvasStore } from "../canvas/canvasStore";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import { setUnderlayVisible } from "../underlay/shownUnderlay";
import { useUnderlayStore } from "../underlay/underlayStore";
import { flattenTree, toggled, type FlatRow, type TreeNode } from "./flatten";
import { showMemberTab } from "../ribbon/contextualTab";

const ICONS: Record<TreeNode["icon"], LucideIcon> = {
  project: Building2,
  grids: Grid3x3,
  grid: Grid2x2,
  grid_lines_x: Columns3,
  grid_lines_y: Rows3,
  grid_line: Minus,
  storeys: Layers,
  storey: Layers2,
  columns: Square,
  column: Square,
  beams: RectangleHorizontal,
  beam: RectangleHorizontal,
  slabs: SquareDashed,
  slab: SquareDashed,
  walls: BrickWall,
  wall: BrickWall,
  foundations: Boxes,
  soils: Mountain,
  soil: Mountain,
  pads: Square,
  pad: Square,
  strips: RectangleHorizontal,
  strip: RectangleHorizontal,
  combined_footings: RectangleEllipsis,
  combined_footing: RectangleEllipsis,
  underlay: FileImage,
};

const gridIdOf = (node: TreeNode) => selectedOfKind([node.select_key ?? ""], "grid")[0] ?? null;
const underlayIdOf = (node: TreeNode) =>
  selectedOfKind([node.select_key ?? ""], "underlay")[0] ?? null;
/** Rows with an eye: grids and underlays. */
const hasEye = (node: TreeNode) =>
  (node.kind === "grid" || node.kind === "underlay") && node.visible !== null;

/** `headerActions` sit after Collapse all in the "Model" header (the sidebar's collapse). */
export function ModelTree({ headerActions }: { headerActions?: ReactNode } = {}) {
  const view = useGridsStoreysStore((s) => s.view);
  const pendingExpanded = useGridsStoreysStore((s) => s.pendingExpanded);
  const setTreeExpanded = useGridsStoreysStore((s) => s.setTreeExpanded);
  const setGridVisible = useGridsStoreysStore((s) => s.setGridVisible);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const setCurrentStorey = useEditorStore((s) => s.setCurrentStorey);
  const selectedIds = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const setMainView = useLayoutStore((s) => s.setMainView);
  const zoomTo = useCanvasStore((s) => s.zoomTo);
  const [focusedKey, setFocusedKey] = useState<string | null>(null);
  const treeRef = useRef<HTMLDivElement>(null);

  const expanded = useMemo(
    () => pendingExpanded ?? view?.tree_expanded ?? [],
    [pendingExpanded, view],
  );
  const rows = useMemo(() => flattenTree(view?.tree ?? null, new Set(expanded)), [view, expanded]);
  if (view === null || rows.length === 0) return null;
  const currentStorey = shownStoreyId(currentStoreyId, view.storeys);
  const tabKey = rows.some((r) => r.node.key === focusedKey) ? focusedKey : rows[0]?.node.key;

  const focusRow = (key: string | null | undefined) => {
    if (key === null || key === undefined) return;
    setFocusedKey(key);
    const rows = treeRef.current?.querySelectorAll<HTMLElement>('[role="treeitem"]') ?? [];
    [...rows].find((element) => element.dataset.key === key)?.focus();
  };
  const setOpen = (key: string, open?: boolean) =>
    void setTreeExpanded(toggled(expanded, key, open));

  /** Label click or Space. */
  const activate = (row: FlatRow) => {
    const { node } = row;
    setFocusedKey(node.key);
    switch (node.kind) {
      case "folder":
        if (row.expandable) setOpen(node.key);
        break;
      case "grid": {
        if (node.select_key !== null) select([node.select_key]);
        setMainView("canvas");
        const extent = view.grids.find((g) => g.id === gridIdOf(node))?.extent ?? null;
        if (extent !== null) zoomTo(extent);
        break;
      }
      case "grid_line":
        if (node.select_key !== null) select([node.select_key]);
        setMainView("canvas");
        break;
      case "soil":
        if (node.select_key !== null) select([node.select_key]);
        setMainView("soils");
        break;
      case "underlay":
        if (node.storey_id !== null) setCurrentStorey(node.storey_id);
        if (node.select_key !== null) select([node.select_key]);
        setMainView("canvas");
        break;
      case "storey":
      case "element":
        if (node.storey_id !== null) setCurrentStorey(node.storey_id);
        if (node.select_key !== null) select([node.select_key]);
        // The contextual tab (spec 28) for a member the user picked here.
        if (node.kind === "element" && node.select_key?.startsWith("element:"))
          showMemberTab(node.select_key.slice("element:".length));
        break;
    }
  };

  /** Double-click or Enter: a grid opens in the Grids tab, an underlay its dialog; the rest
   * act as a click. */
  const open = (row: FlatRow) => {
    if (row.node.kind === "underlay") {
      activate(row);
      const underlay = view.underlays.find((u) => u.id === underlayIdOf(row.node));
      if (underlay !== undefined)
        useUnderlayStore
          .getState()
          .open({ kind: "edit", underlayId: underlay.id, drawingId: underlay.drawing_id });
      return;
    }
    if (row.node.kind !== "grid") return activate(row);
    setFocusedKey(row.node.key);
    if (row.node.select_key !== null) select([row.node.select_key]);
    setMainView("grids");
  };

  const toggleVisible = (node: TreeNode) => {
    const underlayId = underlayIdOf(node);
    if (underlayId !== null && node.visible !== null)
      return void setUnderlayVisible(underlayId, !node.visible);
    const gridId = gridIdOf(node);
    if (gridId !== null && node.visible !== null) void setGridVisible(gridId, !node.visible);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>, row: FlatRow, index: number) => {
    let handled = true;
    switch (event.key) {
      case "ArrowDown":
        focusRow(rows[index + 1]?.node.key);
        break;
      case "ArrowUp":
        focusRow(rows[index - 1]?.node.key);
        break;
      case "Home":
        focusRow(rows[0]?.node.key);
        break;
      case "End":
        focusRow(rows[rows.length - 1]?.node.key);
        break;
      case "ArrowRight":
        if (row.expandable && !row.expanded) setOpen(row.node.key, true);
        else if (row.expanded) focusRow(rows[index + 1]?.node.key);
        break;
      case "ArrowLeft":
        if (row.expanded) setOpen(row.node.key, false);
        else focusRow(row.parentKey);
        break;
      case "Enter":
        open(row);
        break;
      case " ":
        activate(row);
        break;
      case "v":
      case "V":
        if (hasEye(row.node)) toggleVisible(row.node);
        else handled = false;
        break;
      default:
        handled = false;
    }
    if (handled) event.preventDefault();
  };

  const root = rows[0]?.node;
  return (
    <div className="flex flex-col">
      <div className="flex items-center justify-between pb-1 pl-1">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Model</h3>
        <div className="flex items-center">
          <IconButton
            icon={ChevronsDownUp}
            label="Collapse all"
            onClick={() => root && void setTreeExpanded([root.key])}
          />
          {headerActions}
        </div>
      </div>
      <div ref={treeRef} role="tree" aria-label="Model tree" className="flex flex-col text-sm">
        {rows.map((row, index) => (
          <Row
            key={row.node.key}
            row={row}
            selected={row.node.select_key !== null && selectedIds.includes(row.node.select_key)}
            current={row.node.kind === "storey" && row.node.storey_id === currentStorey}
            tabbable={row.node.key === tabKey}
            onActivate={() => activate(row)}
            onOpen={() => open(row)}
            onChevron={() => setOpen(row.node.key)}
            onToggleVisible={() => toggleVisible(row.node)}
            onKeyDown={(event) => onKeyDown(event, row, index)}
            onFocus={() => setFocusedKey(row.node.key)}
          />
        ))}
      </div>
    </div>
  );
}

interface RowProps {
  row: FlatRow;
  selected: boolean;
  current: boolean;
  tabbable: boolean;
  onActivate: () => void;
  onOpen: () => void;
  onChevron: () => void;
  onToggleVisible: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void;
  onFocus: () => void;
}

function Row({ row, selected, current, tabbable, ...on }: RowProps) {
  const { node, level, expandable, expanded } = row;
  const Icon = ICONS[node.icon];
  const Chevron = expanded ? ChevronDown : ChevronRight;
  const hidden = hasEye(node) && node.visible === false;
  const what = node.kind === "grid" ? `grid ${gridIdOf(node) ?? ""}` : `underlay ${node.label}`;
  return (
    <div
      role="treeitem"
      aria-level={level}
      aria-posinset={row.posinset}
      aria-setsize={row.setsize}
      aria-expanded={expandable ? expanded : undefined}
      aria-selected={node.select_key !== null ? selected : undefined}
      aria-keyshortcuts={hasEye(node) ? "V" : undefined}
      data-key={node.key}
      tabIndex={tabbable ? 0 : -1}
      onClick={on.onActivate}
      onDoubleClick={on.onOpen}
      onKeyDown={on.onKeyDown}
      onFocus={on.onFocus}
      className={`relative flex h-6 cursor-default select-none items-center pr-1 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
        selected ? "bg-selection" : "hover:bg-bg"
      } ${hidden ? "text-text-muted" : ""}`}
    >
      {selected && (
        <span
          aria-hidden="true"
          data-testid="selection-bar"
          className="absolute inset-y-0 left-0 w-0.5 bg-accent"
        />
      )}
      {Array.from({ length: level - 1 }, (_, i) => (
        <span
          key={i}
          aria-hidden="true"
          data-testid="indent-guide"
          className="flex h-full w-4 shrink-0 justify-center"
        >
          <span className="h-full border-l border-border" />
        </span>
      ))}
      <span className="flex w-4 shrink-0 justify-center text-text-muted">
        {expandable && (
          <button
            type="button"
            tabIndex={-1}
            aria-label={`${expanded ? "Collapse" : "Expand"} ${node.label}`}
            onClick={(event) => {
              event.stopPropagation();
              on.onChevron();
            }}
            onDoubleClick={(event) => event.stopPropagation()}
            className="rounded hover:text-text"
          >
            <Chevron size={14} aria-hidden="true" />
          </button>
        )}
      </span>
      <Icon size={14} aria-hidden="true" className="mr-1.5 shrink-0 text-text-muted" />
      {current && (
        <span aria-hidden="true" className="mr-1 text-accent">
          ●
        </span>
      )}
      {/* With a detail the label stays whole and the detail truncates first. */}
      <span className={node.detail !== null ? "shrink-0" : "truncate"}>{node.label}</span>
      {current && <span className="sr-only">(current storey)</span>}
      {hidden && <span className="sr-only">(hidden)</span>}
      {node.detail !== null && (
        <span className="ml-2 truncate font-mono text-xs tabular-nums text-text-muted">
          {node.detail}
        </span>
      )}
      <span className="flex-1" />
      {node.count !== null && (
        <span className="ml-2 shrink-0 font-mono text-xs tabular-nums text-text-muted">
          {node.count}
        </span>
      )}
      {hasEye(node) && (
        <button
          type="button"
          tabIndex={-1}
          aria-label={`${node.visible ? "Hide" : "Show"} ${what}`}
          title={`${node.visible ? "Hide" : "Show"} ${node.kind === "grid" ? "grid" : "underlay"} (V)`}
          onClick={(event) => {
            event.stopPropagation();
            on.onToggleVisible();
          }}
          onDoubleClick={(event) => event.stopPropagation()}
          className="ml-1 shrink-0 rounded p-0.5 text-text-muted hover:text-text"
        >
          {node.visible ? (
            <Eye size={14} aria-hidden="true" />
          ) : (
            <EyeOff size={14} aria-hidden="true" />
          )}
        </button>
      )}
    </div>
  );
}
