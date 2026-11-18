import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useCanvasStore } from "./canvasStore";
import type { WorldPoint } from "./transform";

type CursorFormat = ModelView["cursor"];

/** A world coordinate (mm) in the project length unit, with the engine's factor and decimals. */
export function coordinateText(value_mm: number, format: CursorFormat): string {
  const text = (value_mm / format.mm_per_unit).toFixed(format.decimals);
  return /^-0(\.0*)?$/.test(text) ? text.slice(1) : text; // no "-0"
}

export function cursorText(cursor: WorldPoint, format: CursorFormat, snapLabel?: string): string {
  const x = coordinateText(cursor.x_mm, format);
  const y = coordinateText(cursor.y_mm, format);
  const text = `x ${x} · y ${y} ${format.unit_label}`;
  return snapLabel === undefined ? text : `${text} · ${snapLabel}`;
}

/** Cursor position on the plan, in the status bar, while the cursor is over the canvas;
 * when it snaps, the snapped point and what it snapped to; with a placement tool and no
 * snap it accepts, what to do instead. */
export function CursorReadout() {
  const cursor = useCanvasStore((state) => state.cursor);
  const snapped = useCanvasStore((state) => state.snap);
  const hint = useCanvasStore((state) => state.hint);
  const format = useGridsStoreysStore((state) => state.view?.cursor ?? null);
  if (cursor === null || format === null) return null;
  return (
    <span aria-label="Cursor position" className="font-mono tabular-nums">
      {snapped === null
        ? cursorText(cursor, format, hint ?? undefined)
        : cursorText(snapped.point, format, hint ?? snapped.label)}
    </span>
  );
}
