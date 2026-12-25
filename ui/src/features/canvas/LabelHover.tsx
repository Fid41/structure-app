// The full label of the element under the cursor, beside it, when the plan shows it
// shortened or not at all (plan-label cleanup, founder 2026-12-24). Display only.
import { Rect, Text } from "react-konva";
import { CHAR_WIDTH_ratio, ELEMENT_LABEL_FONT_px, FONT_FAMILY } from "./ElementLayer";
import { elementAt, type StoreyPlans } from "./placement";
import { worldToScreen, type ViewTransform, type WorldPoint } from "./transform";
import type { CanvasColours } from "./useCanvasColours";

/** Offset of the hover text from the cursor, and its padding (display values). */
const OFFSET_px = 14;
const PAD_px = 3;

export function LabelHover({
  at,
  plans,
  short,
  transform,
  colours,
}: {
  at: WorldPoint | null;
  plans: StoreyPlans;
  short: ReadonlyMap<string, string>;
  transform: ViewTransform;
  colours: CanvasColours;
}) {
  if (at === null) return null;
  const id = elementAt(at, plans);
  const text = id === null ? undefined : short.get(id);
  if (text === undefined) return null;
  const p = worldToScreen(transform, at);
  const width = text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio + 2 * PAD_px;
  const x = p.x + OFFSET_px;
  const y = p.y + OFFSET_px;
  return (
    <>
      <Rect
        name="label-hover-box"
        x={x}
        y={y}
        width={width}
        height={ELEMENT_LABEL_FONT_px + 2 * PAD_px}
        fill={colours.background}
        stroke={colours.grid}
        strokeWidth={1}
        listening={false}
      />
      <Text
        name="label-hover"
        text={text}
        x={x + PAD_px}
        y={y + PAD_px}
        fontSize={ELEMENT_LABEL_FONT_px}
        fontFamily={FONT_FAMILY}
        fill={colours.text}
        listening={false}
      />
    </>
  );
}
