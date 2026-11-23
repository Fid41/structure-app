// Underlay geometry (spec 11 steps 2b, 3b): built once per drawing, so a 200 000-entity
// underlay stays responsive. Paths are grouped into chunks by layer, by tile (16 × 16 over
// the drawing) and by size class (powers of 4 of a polyline's larger side): a layer toggle
// only changes which chunks are drawn, a redraw skips chunks off screen and chunks whose
// shapes are all under a device pixel (measured, step 3b). Also a grid of vertices for snaps. Everything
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
  cells: Map<string, number[]>; // flat x, y, layer triplets per cell
  bounds: Bounds | null;
}

/** The engine's snap centre of a small closed shape (stored units), with its box. */
export interface GeometryCentre {
  layer: number;
  x: number;
  y: number;
  box: Bounds;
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

/** Polylines of one layer, tile and size class in one path, with their bounds. */
export interface PathChunk {
  layer: number;
  path: Path2D;
  box: Bounds;
  /** The largest polyline's larger side (stored units). */
  max_size: number;
}

export interface PreparedGeometry {
  layers: string[]; // the engine's layer names; a polyline's layer is an index into it
  chunks: PathChunk[];
  texts: GeometryText[];
  index: VertexIndex;
  centres: GeometryCentre[];
}

/** Cells per side of the bounds for the vertex grid: ~1 000 vertices per cell at 200 000. */
const GRID_CELLS_PER_SIDE = 64;
/** Path chunks: tiles per side of the drawing and the size class base (step 3b, measured). */
const CHUNK_TILES_PER_SIDE = 16;
const SIZE_CLASS_BASE = 4;

/** Path2D factory (injected in tests: jsdom has no Path2D). */
export type PathFactory = () => Path2D;

export function prepareGeometry(
  geometry: Geometry,
  newPath: PathFactory = () => new Path2D(),
): PreparedGeometry {
  const bounds = boundsOf(geometry);
  const tile = bounds === null ? 1 : tileSize(bounds);
  const chunks = new Map<string, PathChunk>();
  for (const line of geometry.polylines) {
    const [layer = 0, closed = 0, x0 = 0, y0 = 0] = line;
    let box: Bounds | null = null;
    for (let i = 2; i + 1 < line.length; i += 2) box = grow(box, line[i] ?? 0, line[i + 1] ?? 0);
    if (box === null || bounds === null) continue;
    const size = Math.max(box.maxX - box.minX, box.maxY - box.minY);
    const sizeClass = size < 1 ? 0 : Math.floor(Math.log(size) / Math.log(SIZE_CLASS_BASE));
    const key = `${layer}:${Math.floor((x0 - bounds.minX) / tile)}:${Math.floor((y0 - bounds.minY) / tile)}:${sizeClass}`;
    let chunk = chunks.get(key);
    if (chunk === undefined) {
      chunk = { layer, path: newPath(), box: { ...box }, max_size: size };
      chunks.set(key, chunk);
    }
    chunk.box = grow(grow(chunk.box, box.minX, box.minY), box.maxX, box.maxY);
    chunk.max_size = Math.max(chunk.max_size, size);
    const path = chunk.path;
    for (let i = 2; i + 1 < line.length; i += 2) {
      if (i === 2) path.moveTo(line[i] ?? 0, line[i + 1] ?? 0);
      else path.lineTo(line[i] ?? 0, line[i + 1] ?? 0);
    }
    // Closed outlines end with a line back to their start: Chromium's Path2D.closePath slows
    // down as the path grows (measured: 68 s for a 200 000-entity drawing, step 3b).
    if (closed === 1 && line.length >= 4) path.lineTo(x0, y0);
  }
  return {
    layers: geometry.layers,
    chunks: [...chunks.values()],
    texts: geometry.texts.flatMap(readText),
    index: indexVertices(geometry, bounds),
    centres: (geometry.centres ?? []).flatMap(readCentre),
  };
}

function boundsOf(geometry: Geometry): Bounds | null {
  let bounds: Bounds | null = null;
  for (const line of geometry.polylines)
    for (let i = 2; i + 1 < line.length; i += 2)
      bounds = grow(bounds, line[i] ?? 0, line[i + 1] ?? 0);
  return bounds;
}

function tileSize(b: Bounds): number {
  return Math.max(Math.max(b.maxX - b.minX, b.maxY - b.minY) / CHUNK_TILES_PER_SIDE, 1);
}

function readCentre(raw: number[]): GeometryCentre[] {
  const [layer, x, y, minX, minY, maxX, maxY] = raw;
  if (maxY === undefined || layer === undefined || x === undefined || y === undefined) return [];
  return [{ layer, x, y, box: { minX: minX ?? x, minY: minY ?? y, maxX: maxX ?? x, maxY } }];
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
    const layer = line[0] ?? 0;
    for (let i = 2; i + 1 < line.length; i += 2) {
      const x = line[i] ?? 0;
      const y = line[i + 1] ?? 0;
      const key = `${Math.floor(x / cell)},${Math.floor(y / cell)}`;
      const list = cells.get(key);
      if (list === undefined) cells.set(key, [x, y, layer]);
      else list.push(x, y, layer);
    }
  }
  return { cell, cells, bounds };
}

/** The vertex nearest `at` within `radius` (geometry units), or null; only on `visible`
 * layers when given. Looks only at the cells the radius touches. */
export function nearestVertex(
  index: VertexIndex,
  at: GeometryPoint,
  radius: number,
  visible?: ReadonlySet<number>,
): (GeometryPoint & { layer: number }) | null {
  const c = index.cell;
  const span = Math.ceil(radius / c);
  const cx = Math.floor(at.x / c);
  const cy = Math.floor(at.y / c);
  let best: (GeometryPoint & { layer: number }) | null = null;
  let bestDistance = radius * radius;
  for (let i = cx - span; i <= cx + span; i++) {
    for (let j = cy - span; j <= cy + span; j++) {
      const list = index.cells.get(`${i},${j}`);
      if (list === undefined) continue;
      for (let k = 0; k + 2 < list.length; k += 3) {
        const layer = list[k + 2] ?? 0;
        if (visible !== undefined && !visible.has(layer)) continue;
        const dx = (list[k] ?? 0) - at.x;
        const dy = (list[k + 1] ?? 0) - at.y;
        const d = dx * dx + dy * dy;
        if (d <= bestDistance) {
          bestDistance = d;
          best = { x: list[k] ?? 0, y: list[k + 1] ?? 0, layer };
        }
      }
    }
  }
  return best;
}
