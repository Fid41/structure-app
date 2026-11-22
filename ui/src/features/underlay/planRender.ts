// Drawing an underlay on the plan (spec 11 step 3a). As in the import preview, the drawing
// is rendered into a cache canvas the size of the plan on screen (× device pixel ratio) at a
// settled view; while panning or zooming only that bitmap is moved and scaled, and it is
// rendered again once the gesture stops. The engine's transform places the stored geometry
// in world mm; the plan transform maps world mm to CSS px. Display mapping only.
import type { components } from "../../api/generated/schema";
import type { ViewTransform } from "../canvas/transform";
import type { GeometryText } from "./geometry";
import type { Affine, Size } from "./previewRender";

export type UnderlayTransform = components["schemas"]["TransformOut"];

/** Texts smaller than this on screen are not drawn (founder). */
export const MIN_TEXT_px = 4;

/** Stored geometry units → CSS px: the plan transform after the engine's transform. */
export function planMatrix(t: ViewTransform, u: UnderlayTransform): Affine {
  return {
    a: t.scale * u.a,
    b: -t.scale * u.b,
    c: t.scale * u.c,
    d: -t.scale * u.d,
    e: t.tx + t.scale * u.e,
    f: t.ty - t.scale * u.f,
  };
}

/** Where to show a cache rendered at plan view `cached` for the plan view `now` (a Konva
 * Image's position and scale; the cache holds device pixels). */
export function cachePlacement(
  cached: ViewTransform,
  now: ViewTransform,
  dpr: number,
): { x: number; y: number; scale: number } {
  const r = now.scale / cached.scale;
  return { x: now.tx - r * cached.tx, y: now.ty - r * cached.ty, scale: r / dpr };
}

/** The 2D context calls used for texts (a fake records them in tests). */
export interface TextContext {
  setTransform(a: number, b: number, c: number, d: number, e: number, f: number): void;
  fillText(text: string, x: number, y: number): void;
  font: string;
  fillStyle: string | CanvasGradient | CanvasPattern;
  textBaseline: CanvasTextBaseline;
}

/** Draw the visible-layer texts at least `MIN_TEXT_px` tall and near the screen, upright
 * along their rotation, at screen resolution (the font is sized in device pixels, never
 * scaled up from a tiny font). Returns how many were drawn. */
export function drawTexts(
  ctx: TextContext,
  pixels: Size,
  m: Affine,
  dpr: number,
  texts: readonly GeometryText[],
  visible: ReadonlySet<number>,
  colour: string,
  fontFamily: string,
): number {
  const k = Math.hypot(m.a, m.b); // CSS px per stored unit
  ctx.fillStyle = colour;
  ctx.textBaseline = "alphabetic";
  let drawn = 0;
  let font = "";
  for (const t of texts) {
    const height_px = t.height * k;
    if (height_px < MIN_TEXT_px || !visible.has(t.layer)) continue;
    const px = dpr * (m.a * t.x + m.c * t.y + m.e);
    const py = dpr * (m.b * t.x + m.d * t.y + m.f);
    const size = height_px * dpr;
    const reach = size * (t.text.length + 1); // a generous bound on the text's length
    if (px < -reach || py < -reach || px > pixels.width + reach || py > pixels.height + reach)
      continue;
    const r = (t.rotation_deg * Math.PI) / 180;
    const cos = Math.cos(r);
    const sin = Math.sin(r);
    // Along the text and "down" (opposite its up direction), mapped to the screen, unit length.
    const ax = (m.a * cos + m.c * sin) / k;
    const ay = (m.b * cos + m.d * sin) / k;
    const dx = -(m.a * -sin + m.c * cos) / k;
    const dy = -(m.b * -sin + m.d * cos) / k;
    const next = `${size}px ${fontFamily}`;
    if (next !== font) {
      ctx.font = next;
      font = next;
    }
    ctx.setTransform(ax, ay, dx, dy, px, py);
    ctx.fillText(t.text, 0, 0);
    drawn += 1;
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  return drawn;
}
