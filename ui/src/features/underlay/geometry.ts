// Underlay preview geometry (spec 11 step 2b): built once per drawing, so a 200 000-entity
// underlay stays responsive. One Path2D per layer (a layer toggle only changes which paths
// are drawn, nothing is rebuilt) and a grid of vertices for the base-point snap. Everything
// stays in the engine's stored geometry units: the snapped vertex goes back to the engine as
// it is, and the engine converts it (the UI never converts units).
import type { components } from "../../api/generated/schema";

export type Geometry = components["schemas"]["UnderlayGeometryOut"];

export interface Bounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

export interface GeometryPoint {
  x: number;
  y: number;
}

export interface VertexIndex {
  cell: number;
  cells: Map<string, number[]>; // flat x, y pairs per cell
  bounds: Bounds | null;
}

/** A drawing text in stored units: layer index, insertion point, height, rotation (degrees,
 * anticlockwise), the text. Drawn only; never in the vertex index. */
export interface GeometryText {
  layer: number;
  x: number;
  y: number;
  height: number;
  rotation_deg: number;
  text: string;
}

export interface PreparedGeometry {
  layers: string[]; // the engine's layer names; a polyline's layer is an index into it
  paths: Map<number, Path2D>; // by layer index
  texts: GeometryText[];
  index: VertexIndex;
}

/** Cells per side of the bounds for the vertex grid: ~1 000 vertices per cell at 200 000. */
const GRID_CELLS_PER_SIDE = 64;

/** Path2D factory (injected in tests: jsdom has no Path2D). */
export type PathFactory = () => Path2D;

export function prepareGeometry(
  geometry: Geometry,
  newPath: PathFactory = () => new Path2D(),
): PreparedGeometry {
  const paths = new Map<number, Path2D>();
  let bounds: Bounds | null = null;
  for (const line of geometry.polylines) {
    const [layer = 0, closed = 0] = line;
    let path = paths.get(layer);
    if (path === undefined) {
      path = newPath();
      paths.set(layer, path);
    }
    for (let i = 2; i + 1 < line.length; i += 2) {
      const x = line[i] ?? 0;
      const y = line[i + 1] ?? 0;
      if (i === 2) path.moveTo(x, y);
      else path.lineTo(x, y);
      bounds = grow(bounds, x, y);
    }
    if (closed === 1) path.closePath();
  }
  return {
    layers: geometry.layers,
    paths,
    texts: geometry.texts.flatMap(readText),
    index: indexVertices(geometry, bounds),
  };
}

function readText(raw: (number | string)[]): GeometryText[] {
  const [layer, x, y, height, rotation_deg, text] = raw;
  if (
    typeof layer !== "number" ||
    typeof x !== "number" ||
    typeof y !== "number" ||
    typeof height !== "number" ||
    typeof rotation_deg !== "number" ||
    typeof text !== "string"
  )
    return [];
  return [{ layer, x, y, height, rotation_deg, text }];
}

function grow(b: Bounds | null, x: number, y: number): Bounds {
  if (b === null) return { minX: x, minY: y, maxX: x, maxY: y };
  if (x < b.minX) b.minX = x;
  if (y < b.minY) b.minY = y;
  if (x > b.maxX) b.maxX = x;
  if (y > b.maxY) b.maxY = y;
  return b;
}

function indexVertices(geometry: Geometry, bounds: Bounds | null): VertexIndex {
  const span = bounds === null ? 1 : Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY);
  const cell = Math.max(span / GRID_CELLS_PER_SIDE, 1);
  const cells = new Map<string, number[]>();
  for (const line of geometry.polylines) {
    for (let i = 2; i + 1 < line.length; i += 2) {
      const x = line[i] ?? 0;
      const y = line[i + 1] ?? 0;
      const key = `${Math.floor(x / cell)},${Math.floor(y / cell)}`;
      const list = cells.get(key);
      if (list === undefined) cells.set(key, [x, y]);
      else list.push(x, y);
    }
  }
  return { cell, cells, bounds };
}

/** The vertex nearest `at` within `radius` (geometry units), or null. Looks only at the
 * cells the radius touches. */
export function nearestVertex(
  index: VertexIndex,
  at: GeometryPoint,
  radius: number,
): GeometryPoint | null {
  const c = index.cell;
  const span = Math.ceil(radius / c);
  const cx = Math.floor(at.x / c);
  const cy = Math.floor(at.y / c);
  let best: GeometryPoint | null = null;
  let bestDistance = radius * radius;
  for (let i = cx - span; i <= cx + span; i++) {
    for (let j = cy - span; j <= cy + span; j++) {
      const list = index.cells.get(`${i},${j}`);
      if (list === undefined) continue;
      for (let k = 0; k + 1 < list.length; k += 2) {
        const dx = (list[k] ?? 0) - at.x;
        const dy = (list[k + 1] ?? 0) - at.y;
        const d = dx * dx + dy * dy;
        if (d <= bestDistance) {
          bestDistance = d;
          best = { x: list[k] ?? 0, y: list[k + 1] ?? 0 };
        }
      }
    }
  }
  return best;
}
