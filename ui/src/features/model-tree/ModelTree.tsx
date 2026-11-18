// Sidebar → Elements model tree (unit 3.5c), like a building tree: Grids · Storeys ·
// Elements of the current storey · Foundations. Click a grid: select it, highlight it on the
// canvas and zoom to it; double-click or Enter: open it in Grids & Storeys. Click a storey:
// make it the current storey (same as the top-bar picker). Keyboard: ↑ ↓ Home End move,
// → expands or enters a section, ← collapses or goes to the parent, Enter opens, Space
// selects, V shows or hides the focused grid.
import { ChevronDown, ChevronRight, Eye, EyeOff } from "lucide-react";
import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { focusRing } from "../../components/styles";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useSelectionStore } from "../selection/selectionStore";
import { useLayoutStore } from "../shell/layoutStore";
import { treeRows, type GridRow, type TreeRow } from "./treeItems";

const INDENT_px = 14;

export function ModelTree() {
  const view = useGridsStoreysStore((s) => s.view);
  const setGridVisible = useGridsStoreysStore((s) => s.setGridVisible);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const setCurrentStorey = useEditorStore((s) => s.setCurrentStorey);
  const selectedIds = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const setMainView = useLayoutStore((s) => s.setMainView);
  const zoomTo = useCanvasStore((s) => s.zoomTo);
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [focusedKey, setFocusedKey] = useState<string | null>(null);
  const rowRefs = useRef(new Map<string, HTMLDivElement>());

  const rows = useMemo(
    () => treeRows(view, currentStoreyId, collapsed),
    [view, currentStoreyId, collapsed],
  );
  if (rows.length === 0) return null;
  // The focus stop: the focused row while it is shown, else the first row.
  const tabKey = rows.some((r) => r.key === focusedKey) ? focusedKey : (rows[0]?.key ?? null);

  const focusRow = (key: string | undefined) => {
    if (key === undefined) return;
    setFocusedKey(key);
    rowRefs.current.get(key)?.focus();
  };
  const toggleSection = (key: string, expand?: boolean) =>
    setCollapsed((old) => {
      const next = new Set(old);
      if (expand ?? next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  /** Click or Space: select (grid: zoom to it on the canvas; storey: make it current). */
  const activate = (row: TreeRow) => {
    setFocusedKey(row.key);
    if (row.kind === "grid") {
      select([row.key]);
      setMainView("canvas");
      if (row.extent !== null) zoomTo(row.extent);
    } else if (row.kind === "storey") {
      select([row.key]);
      setCurrentStorey(row.storeyId);
    } else if (row.kind === "section" && row.expandable) {
      toggleSection(row.key);
    }
  };

  /** Double-click or Enter: open (grid: Grids & Storeys on that grid). */
  const open = (row: TreeRow) => {
    if (row.kind === "grid") {
      setFocusedKey(row.key);
      select([row.key]);
      setMainView("gridsStoreys");
    } else {
      activate(row);
    }
  };

  const toggleVisible = (row: GridRow) => void setGridVisible(row.gridId, !row.visible);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>, row: TreeRow, index: number) => {
    let handled = true;
    switch (event.key) {
      case "ArrowDown":
        focusRow(rows[index + 1]?.key);
        break;
      case "ArrowUp":
        focusRow(rows[index - 1]?.key);
        break;
      case "Home":
        focusRow(rows[0]?.key);
        break;
      case "End":
        focusRow(rows[rows.length - 1]?.key);
        break;
      case "ArrowRight":
        if (row.kind === "section" && row.expandable && !row.expanded) toggleSection(row.key, true);
        else if (row.kind === "section" && row.expanded) focusRow(rows[index + 1]?.key);
        break;
      case "ArrowLeft":
        if (row.kind === "section" && row.expanded) toggleSection(row.key, false);
        else if (row.parent !== null) focusRow(row.parent);
        break;
      case "Enter":
        open(row);
        break;
      case " ":
        activate(row);
        break;
      case "v":
      case "V":
        if (row.kind === "grid") toggleVisible(row);
        else handled = false;
        break;
      default:
        handled = false;
    }
    if (handled) event.preventDefault();
  };

  return (
    <div role="tree" aria-label="Model tree" className="flex flex-col text-sm">
      {rows.map((row, index) => {
        const selected =
          (row.kind === "grid" || row.kind === "storey") && selectedIds.includes(row.key);
        const muted = row.kind === "grid" && !row.visible;
        return (
          <div
            key={row.key}
            ref={(element) => {
              if (element) rowRefs.current.set(row.key, element);
              else rowRefs.current.delete(row.key);
            }}
            role="treeitem"
            aria-level={row.level}
            aria-posinset={row.posinset}
            aria-setsize={row.setsize}
            aria-expanded={row.kind === "section" && row.expandable ? row.expanded : undefined}
            aria-selected={row.kind === "grid" || row.kind === "storey" ? selected : undefined}
            aria-keyshortcuts={row.kind === "grid" ? "V" : undefined}
            tabIndex={row.key === tabKey ? 0 : -1}
            onClick={() => activate(row)}
            onDoubleClick={() => open(row)}
            onKeyDown={(event) => onKeyDown(event, row, index)}
            onFocus={() => setFocusedKey(row.key)}
            style={{ paddingLeft: (row.level - 1) * INDENT_px + 4 }}
            className={`flex h-7 cursor-default select-none items-center gap-1 rounded border-l-2 pr-1 ${
              selected ? "border-accent bg-bg text-text" : "border-transparent hover:bg-bg"
            } ${muted ? "text-text-muted" : ""} ${focusRing}`}
          >
            <RowContent row={row} onToggleVisible={toggleVisible} />
          </div>
        );
      })}
    </div>
  );
}

function RowContent({
  row,
  onToggleVisible,
}: {
  row: TreeRow;
  onToggleVisible: (row: GridRow) => void;
}) {
  switch (row.kind) {
    case "section": {
      const Chevron = row.expanded ? ChevronDown : ChevronRight;
      return (
        <>
          <span className="w-4 shrink-0 text-text-muted" aria-hidden="true">
            {row.expandable && <Chevron size={14} />}
          </span>
          <span className="truncate font-medium">
            {row.label}
            {row.count !== null && ` (${row.count})`}
          </span>
          {row.detail !== null && <span className="truncate text-text-muted">· {row.detail}</span>}
        </>
      );
    }
    case "grid": {
      const Icon = row.visible ? Eye : EyeOff;
      const action = row.visible ? "Hide" : "Show";
      return (
        <>
          <span className="flex-1 truncate">{row.label}</span>
          {!row.visible && <span className="sr-only">(hidden)</span>}
          <button
            type="button"
            tabIndex={-1}
            aria-label={`${action} grid ${row.gridId}`}
            title={`${action} grid ${row.gridId} (V)`}
            onClick={(event) => {
              event.stopPropagation();
              onToggleVisible(row);
            }}
            onDoubleClick={(event) => event.stopPropagation()}
            className="shrink-0 rounded p-0.5 text-text-muted hover:text-text"
          >
            <Icon size={14} aria-hidden="true" />
          </button>
        </>
      );
    }
    case "storey":
      return (
        <>
          <span className="w-3 shrink-0 text-accent" aria-hidden="true">
            {row.current ? "●" : ""}
          </span>
          <span className="flex-1 truncate">{row.label}</span>
          {row.current && <span className="sr-only">(current storey)</span>}
          <span className="shrink-0 font-mono tabular-nums text-text-muted">{row.levelText}</span>
        </>
      );
    case "category":
      return (
        <>
          <span className="flex-1 truncate">{row.label}</span>
          <span className="shrink-0 font-mono tabular-nums text-text-muted">{row.count}</span>
        </>
      );
  }
}
