// Elements on the plan (spec 09 step 4b; filled by spec 10). They are drawn in world mm
// inside one group that carries the screen transform, so panning and zooming change only
// the group's position and scale: the element shapes are not rebuilt or re-rendered
// (`ElementShapes` is memoised on its data). Lines keep a constant on-screen width.
import { memo } from "react";
import { Group, Line } from "react-konva";
import type { ElementSegment } from "./snapping";
import { groupTransform, type ViewTransform } from "./transform";

export const ELEMENT_STROKE_px = 2;

const ElementShapes = memo(function ElementShapes({
  segments,
  stroke,
}: {
  segments: readonly ElementSegment[];
  stroke: string;
}) {
  return (
    <>
      {segments.map((s) => (
        <Line
          key={s.id}
          name="element-segment"
          points={[s.start.x_mm, s.start.y_mm, s.end.x_mm, s.end.y_mm]}
          stroke={stroke}
          strokeWidth={ELEMENT_STROKE_px}
          strokeScaleEnabled={false}
          listening={false}
          perfectDrawEnabled={false}
        />
      ))}
    </>
  );
});

export function ElementLayer({
  segments,
  transform,
  stroke,
}: {
  segments: readonly ElementSegment[];
  transform: ViewTransform;
  stroke: string;
}) {
  return (
    <Group name="world" {...groupTransform(transform)} listening={false}>
      <ElementShapes segments={segments} stroke={stroke} />
    </Group>
  );
}
