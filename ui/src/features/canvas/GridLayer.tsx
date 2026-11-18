import { Circle, Group, Line, Text } from "react-konva";
import type { CanvasColours } from "./useCanvasColours";
import {
  BUBBLE_RADIUS_px,
  DIMENSION_FONT_px,
  GRID_LINE_DASH_px,
  GRID_LINE_WIDTH_px,
  LABEL_FONT_px,
  SELECTED_GRID_LINE_WIDTH_px,
  type GridShapes,
} from "./gridShapes";

const FONT_FAMILY = "Inter Variable, ui-sans-serif, sans-serif";
const MONO_FAMILY = "JetBrains Mono Variable, ui-monospace, monospace";

const stroke = (selected: boolean, colours: CanvasColours) =>
  selected ? colours.accent : colours.grid;
const width = (selected: boolean) => (selected ? SELECTED_GRID_LINE_WIDTH_px : GRID_LINE_WIDTH_px);

/** Grid lines (dash-dot), bubbles at both ends and dimension rows, all in screen pixels.
 * The selected grid's lines and bubbles are drawn in the accent colour. */
export function GridLayer({ shapes, colours }: { shapes: GridShapes; colours: CanvasColours }) {
  return (
    <>
      {shapes.lines.map((line) => (
        <Line
          key={line.key}
          name="grid-line"
          points={line.points}
          stroke={stroke(line.selected, colours)}
          strokeWidth={width(line.selected)}
          dash={GRID_LINE_DASH_px}
          listening={false}
          perfectDrawEnabled={false}
        />
      ))}
      {shapes.bubbles.map((bubble) => (
        <Group key={bubble.key} name="grid-bubble" x={bubble.centre.x} y={bubble.centre.y}>
          <Circle
            radius={BUBBLE_RADIUS_px}
            fill={colours.background}
            stroke={stroke(bubble.selected, colours)}
            strokeWidth={width(bubble.selected)}
            listening={false}
          />
          <Text
            text={bubble.label}
            width={2 * BUBBLE_RADIUS_px}
            height={2 * BUBBLE_RADIUS_px}
            offsetX={BUBBLE_RADIUS_px}
            offsetY={BUBBLE_RADIUS_px}
            align="center"
            verticalAlign="middle"
            fontSize={LABEL_FONT_px}
            fontFamily={FONT_FAMILY}
            fill={colours.text}
            listening={false}
          />
        </Group>
      ))}
      {shapes.dimensions.map((dimension) => (
        <Group key={dimension.key} name="grid-dimension">
          <Line
            points={dimension.points}
            stroke={colours.grid}
            strokeWidth={GRID_LINE_WIDTH_px}
            listening={false}
          />
          {dimension.ticks.map((tick, i) => (
            <Line
              key={i}
              points={tick}
              stroke={colours.grid}
              strokeWidth={GRID_LINE_WIDTH_px}
              listening={false}
            />
          ))}
          {dimension.texts.map((label) => (
            <Text
              key={label.key}
              text={label.text}
              x={label.at.x}
              y={label.at.y}
              width={label.width}
              offsetX={label.width / 2}
              offsetY={DIMENSION_FONT_px / 2}
              rotation={label.rotation}
              align="center"
              fontSize={DIMENSION_FONT_px}
              fontFamily={MONO_FAMILY}
              fill={colours.text}
              listening={false}
            />
          ))}
        </Group>
      ))}
    </>
  );
}
