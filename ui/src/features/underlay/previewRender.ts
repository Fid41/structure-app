// Drawing the underlay preview (spec 11 step 2b). The drawing is rendered into a cache
// canvas the size of the preview on screen (CSS size × device pixel ratio), never the size
// of the drawing's extent, so a 1 km drawing zoomed in still renders (browser canvases fail
// beyond ~16 000 px a side / 268 M pixels). While panning or zooming only the cached bitmap
// is moved; it is rendered again, sharp, once the gesture stops. Display mapping only.

/** Geometry units → CSS px: x' = tx + scale·x, y' = ty − scale·y (plan y up). */
export interface PreviewView {
  scale: number;
  tx: number;
  ty: number;
}

export interface Size {
  width: number;
  height: number;
}

/** The 2D context calls used here (a fake records them in tests). */
export interface PreviewContext {
  setTransform(a: number, b: number, c: number, d: number, e: number, f: number): void;
  clearRect(x: number, y: number, w: number, h: number): void;
  stroke(path: Path2D): void;
  drawImage(image: CanvasImageSource, x: number, y: number): void;
  lineWidth: number;
  strokeStyle: string | CanvasGradient | CanvasPattern;
}

/** Pixel size of the cache canvas: the screen area only. */
export function cacheSize(size: Size, dpr: number): Size {
  return {
    width: Math.max(1, Math.round(size.width * dpr)),
    height: Math.max(1, Math.round(size.height * dpr)),
  };
}

/** Geometry units → CSS px as a full 2D affine map (rotation and scale; the plan underlay):
 * x' = a x + c y + e, y' = b x + d y + f. */
export interface Affine {
  a: number;
  b: number;
  c: number;
  d: number;
  e: number;
  f: number;
}

/** The preview view as an affine map. */
export function viewMatrix(view: PreviewView): Affine {
  return { a: view.scale, b: 0, c: 0, d: -view.scale, e: view.tx, f: view.ty };
}

/** Render the visible layers at `view` (into the cache canvas). */
export function renderLayers(
  ctx: PreviewContext,
  pixels: Size,
  view: PreviewView,
  dpr: number,
  paths: Map<number, Path2D>,
  visible: ReadonlySet<number>,
  colour: string,
): number {
  return strokeLayers(ctx, pixels, viewMatrix(view), dpr, paths, visible, colour);
}

/** Clear the cache and stroke the visible layers at `m` (CSS px), 1 CSS px wide. The map is
 * a similarity (uniform scale), so its scale is |(a, b)|. */
export function strokeLayers(
  ctx: PreviewContext,
  pixels: Size,
  m: Affine,
  dpr: number,
  paths: Map<number, Path2D>,
  visible: ReadonlySet<number>,
  colour: string,
): number {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, pixels.width, pixels.height);
  ctx.setTransform(dpr * m.a, dpr * m.b, dpr * m.c, dpr * m.d, dpr * m.e, dpr * m.f);
  ctx.lineWidth = 1 / Math.hypot(m.a, m.b); // 1 CSS px at any zoom
  ctx.strokeStyle = colour;
  let drawn = 0;
  for (const [layer, path] of paths) {
    if (!visible.has(layer)) continue;
    ctx.stroke(path);
    drawn += 1;
  }
  return drawn;
}

/** Show the cache rendered at `cached` as if rendered at `view` (moved and scaled). */
export function blitCache(
  ctx: PreviewContext,
  pixels: Size,
  cache: CanvasImageSource,
  cached: PreviewView,
  view: PreviewView,
  dpr: number,
): void {
  const r = view.scale / cached.scale;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, pixels.width, pixels.height);
  ctx.setTransform(r, 0, 0, r, dpr * (view.tx - r * cached.tx), dpr * (view.ty - r * cached.ty));
  ctx.drawImage(cache, 0, 0);
}

export function toGeometry(view: PreviewView, x: number, y: number): { x: number; y: number } {
  return { x: (x - view.tx) / view.scale, y: (view.ty - y) / view.scale };
}

export function toScreen(view: PreviewView, x: number, y: number): { x: number; y: number } {
  return { x: view.tx + view.scale * x, y: view.ty - view.scale * y };
}

export function zoomAbout(view: PreviewView, x: number, y: number, factor: number): PreviewView {
  const scale = view.scale * factor;
  return { scale, tx: x - (x - view.tx) * factor, ty: y - (y - view.ty) * factor };
}

export function fitBounds(
  bounds: { minX: number; minY: number; maxX: number; maxY: number } | null,
  size: Size,
  margin_px: number,
): PreviewView {
  if (bounds === null || size.width <= 0 || size.height <= 0)
    return { scale: 1, tx: 0, ty: size.height };
  const w = Math.max(bounds.maxX - bounds.minX, 1);
  const h = Math.max(bounds.maxY - bounds.minY, 1);
  const scale = Math.min((size.width - 2 * margin_px) / w, (size.height - 2 * margin_px) / h);
  const tx = (size.width - scale * w) / 2 - scale * bounds.minX;
  const ty = (size.height + scale * h) / 2 + scale * bounds.minY;
  return { scale, tx, ty };
}
