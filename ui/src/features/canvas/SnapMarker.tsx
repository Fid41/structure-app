import { Circle, Group, Line, Rect, Text } from "react-konva";
import type { SnapResult } from "./snapping";
import type { CanvasColours } from "./useCanvasColours";

// Marker drawing in screen pixels (style values). The shape says the kind without colour:
// square = intersection, circle = endpoint, triangle = midpoint, × = on a line, diamond =
// underlay vertex, circle with a cross = underlay centre; the label beside it says it in
// words.
export const SNAP_MARKER_px = 6; // half size
export const SNAP_MARKER_STROKE_px = 2;
export const SNAP_LABEL_OFFSET_px = { x: 10, y: -20 };
export const SNAP_LABEL_FONT_px = 11;

export function SnapMarker({ snap, colours }: { snap: SnapResult; colours: CanvasColours }) {
  const s = SNAP_MARKER_px;
  const stroke = { stroke: colours.accent, strokeWidth: SNAP_MARKER_STROKE_px, listening: false };
  let shape;
  switch (snap.kind) {
    case "intersection":
      shape = (
        <Rect name="snap-intersection" x={-s} y={-s} width={2 * s} height={2 * s} {...stroke} />
      );
      break;
    case "endpoint":
      shape = <Circle name="snap-endpoint" radius={s} {...stroke} />;
      break;
    case "midpoint":
      shape = <Line name="snap-midpoint" points={[0, -s, s, s, -s, s]} closed {...stroke} />;
      break;
    case "underlay_vertex":
      shape = (
        <Line name="snap-underlay-vertex" points={[0, -s, s, 0, 0, s, -s, 0]} closed {...stroke} />
      );
      break;
    case "underlay_centre":
      shape = (
        <Group name="snap-underlay-centre">
          <Circle radius={s} {...stroke} />
          <Line points={[-s, 0, s, 0]} {...stroke} />
          <Line points={[0, -s, 0, s]} {...stroke} />
        </Group>
      );
      break;
    case "line":
      shape = (
        <Group name="snap-line">
          <Line points={[-s, -s, s, s]} {...stroke} />
          <Line points={[-s, s, s, -s]} {...stroke} />
        </Group>
      );
      break;
  }
  return (
    <Group name="snap-marker" x={snap.screen.x} y={snap.screen.y} listening={false}>
      {shape}
      <Text
        name="snap-label"
        text={snap.label}
        x={SNAP_LABEL_OFFSET_px.x}
        y={SNAP_LABEL_OFFSET_px.y}
        fontSize={SNAP_LABEL_FONT_px}
        fontFamily="Inter Variable, ui-sans-serif, sans-serif"
        fill={colours.text}
        listening={false}
      />
    </Group>
  );
}
