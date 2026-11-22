// The one screen transform of the plan canvas (spec 09 step 3). World units are mm with
// plan y up (as the engine sends them); screen units are CSS pixels with y down.
//   screen x = tx + scale × x_mm,   screen y = ty − scale × y_mm
// Display mapping only: no engineering number is made here.

export interface ViewTransform {
  /** Pixels per mm. */
  scale: number;
  tx: number;
  ty: number;
}

export interface ScreenPoint {
  x: number;
  y: number;
}

export interface WorldPoint {
  x_mm: number;
  y_mm: number;
}

/** A unit direction in plan (y up), as the engine sends it. */
export interface PlanVector {
  x: number;
  y: number;
}

export interface Extent {
  min_x_mm: number;
  min_y_mm: number;
  max_x_mm: number;
  max_y_mm: number;
}

export interface Viewport {
  width: number;
  height: number;
}

// Zoom limits: 1 px = 500 mm out to 1 px = 0.5 mm in.
export const MIN_SCALE_px_per_mm = 0.002;
export const MAX_SCALE_px_per_mm = 2;
/** Zoom factor of one wheel notch. */
export const WHEEL_ZOOM_FACTOR = 1.15;
/** The plan area shown before any grid exists (a starting view, mm). */
export const DEFAULT_EXTENT: Extent = {
  min_x_mm: -2000,
  min_y_mm: -2000,
  max_x_mm: 18000,
  max_y_mm: 13000,
};

/** The box around both extents (either may be missing); null when both are. */
export function unionExtent(a: Extent | null, b: Extent | null): Extent | null {
  if (a === null) return b;
  if (b === null) return a;
  return {
    min_x_mm: Math.min(a.min_x_mm, b.min_x_mm),
    min_y_mm: Math.min(a.min_y_mm, b.min_y_mm),
    max_x_mm: Math.max(a.max_x_mm, b.max_x_mm),
    max_y_mm: Math.max(a.max_y_mm, b.max_y_mm),
  };
}

export function clampScale(scale: number): number {
  return Math.min(MAX_SCALE_px_per_mm, Math.max(MIN_SCALE_px_per_mm, scale));
}

export function worldToScreen(t: ViewTransform, p: WorldPoint): ScreenPoint {
  return { x: t.tx + t.scale * p.x_mm, y: t.ty - t.scale * p.y_mm };
}

export function screenToWorld(t: ViewTransform, p: ScreenPoint): WorldPoint {
  return { x_mm: (p.x - t.tx) / t.scale, y_mm: (t.ty - p.y) / t.scale };
}

/** Konva group attributes that draw world mm (plan y up) under `t`: the same mapping as
 * `worldToScreen`, applied by the canvas, so a pan only changes these numbers. */
export function groupTransform(t: ViewTransform): {
  x: number;
  y: number;
  scaleX: number;
  scaleY: number;
} {
  return { x: t.tx, y: t.ty, scaleX: t.scale, scaleY: -t.scale };
}

/** A plan direction as a screen direction (y flipped). */
export function screenDirection(v: PlanVector): ScreenPoint {
  return { x: v.x, y: -v.y };
}

/** `p` moved `distance_px` along the plan direction `v`. */
export function offsetAlong(p: ScreenPoint, v: PlanVector, distance_px: number): ScreenPoint {
  const d = screenDirection(v);
  return { x: p.x + d.x * distance_px, y: p.y + d.y * distance_px };
}

/** Konva rotation (degrees clockwise on screen) of text at a plan angle (anticlockwise). */
export function screenRotation(planAngle_deg: number): number {
  return planAngle_deg === 0 ? 0 : -planAngle_deg;
}

export function panBy(t: ViewTransform, dx: number, dy: number): ViewTransform {
  return { ...t, tx: t.tx + dx, ty: t.ty + dy };
}

/** Zoom by `factor` keeping the world point under `at` where it is. */
export function zoomAt(t: ViewTransform, at: ScreenPoint, factor: number): ViewTransform {
  const scale = clampScale(t.scale * factor);
  const world = screenToWorld(t, at);
  return { scale, tx: at.x - scale * world.x_mm, ty: at.y + scale * world.y_mm };
}

/** The transform that shows `extent` centred in the viewport, `margin_px` clear on each side. */
export function fitTo(extent: Extent | null, viewport: Viewport, margin_px: number): ViewTransform {
  const e = extent ?? DEFAULT_EXTENT;
  const width_mm = Math.max(e.max_x_mm - e.min_x_mm, 1);
  const height_mm = Math.max(e.max_y_mm - e.min_y_mm, 1);
  const usable_w = Math.max(viewport.width - 2 * margin_px, 1);
  const usable_h = Math.max(viewport.height - 2 * margin_px, 1);
  const scale = clampScale(Math.min(usable_w / width_mm, usable_h / height_mm));
  const centre_x_mm = (e.min_x_mm + e.max_x_mm) / 2;
  const centre_y_mm = (e.min_y_mm + e.max_y_mm) / 2;
  return {
    scale,
    tx: viewport.width / 2 - scale * centre_x_mm,
    ty: viewport.height / 2 + scale * centre_y_mm,
  };
}
