// The shown storey's underlay on the plan (spec 11 step 3a): greyed, locked (the layer takes
// no clicks), under the grids and every element. Rendered into a cache canvas the size of
// the plan on screen; a pan or zoom only moves and scales that bitmap (one Konva Image), and
// it is rendered again, sharp, `SETTLE_ms` after the gesture stops. A change of what is drawn
// (layers, colour, the engine's placement, size) renders at once. Opacity is the image's, so
// changing it redraws nothing.
import { useEffect, useMemo, useRef, useState } from "react";
import { Image } from "react-konva";
import type { components } from "../../api/generated/schema";
import type { PreparedGeometry } from "../underlay/geometry";
import {
  cachePlacement,
  drawTexts,
  planMatrix,
  type UnderlayTransform,
} from "../underlay/planRender";
import { cacheSize, strokeLayers } from "../underlay/previewRender";
import type { ViewTransform, Viewport } from "./transform";

type Underlay = components["schemas"]["UnderlayOut"];

export const SETTLE_ms = 150;

interface Props {
  underlay: Underlay;
  prepared: PreparedGeometry;
  transform: ViewTransform;
  size: Viewport;
  colour: string;
}

interface Cache {
  canvas: HTMLCanvasElement;
  view: ViewTransform;
}

function fontFamily(): string {
  const token = getComputedStyle(document.documentElement).getPropertyValue("--font-sans").trim();
  return token === "" ? "sans-serif" : token;
}

export function UnderlayLayer({ underlay, prepared, transform, size, colour }: Props) {
  const dpr = window.devicePixelRatio || 1;
  const [cache, setCache] = useState<Cache | null>(null);
  const drawn = useRef<object | null>(null); // what the cache holds, apart from the plan view
  // Keyed by value: each engine response is a new object, and an opacity change must not
  // redraw the drawing.
  const layersKey = JSON.stringify(underlay.layers.filter((l) => l.shown).map((l) => l.name));
  const placedKey = JSON.stringify(underlay.transform);
  const visible = useMemo(() => {
    const shown = new Set(JSON.parse(layersKey) as string[]);
    return new Set(prepared.layers.flatMap((name, i) => (shown.has(name) ? [i] : [])));
  }, [prepared, layersKey]);
  const placed = useMemo(() => JSON.parse(placedKey) as UnderlayTransform, [placedKey]);
  const content = useMemo(
    () => ({ prepared, visible, colour, placed, size, dpr }),
    [prepared, visible, colour, placed, size, dpr],
  );

  useEffect(() => {
    const changed = drawn.current !== content;
    const timer = window.setTimeout(
      () => {
        const pixels = cacheSize(size, dpr);
        const canvas = document.createElement("canvas");
        canvas.width = pixels.width;
        canvas.height = pixels.height;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        const m = planMatrix(transform, placed);
        strokeLayers(ctx, pixels, m, dpr, prepared.chunks, visible, colour);
        drawTexts(ctx, pixels, m, dpr, prepared.texts, visible, colour, fontFamily());
        drawn.current = content;
        setCache({ canvas, view: transform });
      },
      changed ? 0 : SETTLE_ms,
    );
    return () => window.clearTimeout(timer);
  }, [transform, content, size, dpr, prepared, visible, colour, placed]);

  if (cache === null) return null;
  const at = cachePlacement(cache.view, transform, dpr);
  return (
    <Image
      name="underlay-image"
      image={cache.canvas}
      x={at.x}
      y={at.y}
      scaleX={at.scale}
      scaleY={at.scale}
      opacity={underlay.opacity_percent / 100}
      listening={false}
    />
  );
}
