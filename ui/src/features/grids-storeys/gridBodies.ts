// Request bodies for editing a grid, rebuilt from the engine's m view. Only engine values
// are copied and reordered here; the engine works out every offset (spec 09 step 2b).
//
// Edits (label, spacing, move, origin) send the first line on each axis by its offset and
// every other line by its spacing, so a bay keeps its size when lines move. Deleting a line
// sends every other line by its offset, so nothing else moves and the two bays merge
// (founder).
import type { components } from "../../api/generated/schema";

export type GridView = components["schemas"]["GridOut"];
export type GridLineView = GridView["lines"][number];
export type GridBody = components["schemas"]["GridIn"];
export type GridLineBody = components["schemas"]["GridLineIn"];
export type Axis = GridLineView["axis"];

export const AXES: readonly Axis[] = ["x", "y"];

interface Row {
  label: string;
  axis: Axis;
  offset_m: number;
  spacing_m: number | null;
}

function rows(grid: GridView, axis: Axis): Row[] {
  return grid.lines
    .filter((line) => line.axis === axis)
    .map(({ label, offset_m, spacing_m }) => ({ label, axis, offset_m, spacing_m }));
}

export function linesOn(grid: GridView, axis: Axis): GridLineView[] {
  return grid.lines.filter((line) => line.axis === axis);
}

function bySpacing(axisRows: Row[]): GridLineBody[] {
  return axisRows.map((row, i) =>
    i === 0 || row.spacing_m === null
      ? { label: row.label, axis: row.axis, offset_m: row.offset_m }
      : { label: row.label, axis: row.axis, spacing_m: row.spacing_m },
  );
}

function body(grid: GridView, lines: GridLineBody[], origin?: Partial<GridBody>): GridBody {
  return {
    grid_type: grid.grid_type,
    origin_x_m: grid.origin_x_m,
    origin_y_m: grid.origin_y_m,
    angle_deg: grid.angle_deg,
    ...origin,
    lines,
  };
}

/** Rebuild with `change` applied to the rows of `axis` (spacing form). */
function edited(grid: GridView, axis: Axis, change: (axisRows: Row[]) => Row[]): GridBody {
  const lines = AXES.flatMap((a) => bySpacing(a === axis ? change(rows(grid, a)) : rows(grid, a)));
  return body(grid, lines);
}

export function withLabel(grid: GridView, axis: Axis, index: number, label: string): GridBody {
  return edited(grid, axis, (r) => r.map((row, i) => (i === index ? { ...row, label } : row)));
}

export function withSpacing(
  grid: GridView,
  axis: Axis,
  index: number,
  spacing_m: number,
): GridBody {
  return edited(grid, axis, (r) => r.map((row, i) => (i === index ? { ...row, spacing_m } : row)));
}

/** Swap rows `index` and `index + direction`; a bay's spacing moves with its row. The row
 * that becomes first takes the axis's start offset and hands its spacing to the old first. */
export function moved(grid: GridView, axis: Axis, index: number, direction: -1 | 1): GridBody {
  return edited(grid, axis, (r) => {
    const other = index + direction;
    if (other < 0 || other >= r.length) return r;
    const next = [...r];
    const [a, b] = [next[index], next[other]];
    if (!a || !b) return r;
    next[index] = b;
    next[other] = a;
    const first = next[0];
    const second = next[1];
    if (first && second && (index === 0 || other === 0)) {
      next[0] = { ...first, offset_m: r[0]?.offset_m ?? 0, spacing_m: null };
      next[1] = { ...second, spacing_m: first.spacing_m };
    }
    return next;
  });
}

export function withoutLine(grid: GridView, axis: Axis, index: number): GridBody {
  const lines = AXES.flatMap((a) =>
    rows(grid, a)
      .filter((_, i) => a !== axis || i !== index)
      .map((row) => ({ label: row.label, axis: row.axis, offset_m: row.offset_m })),
  );
  return body(grid, lines);
}

export function withOrigin(grid: GridView, origin: Partial<GridBody>): GridBody {
  return body(
    grid,
    AXES.flatMap((a) => bySpacing(rows(grid, a))),
    origin,
  );
}
