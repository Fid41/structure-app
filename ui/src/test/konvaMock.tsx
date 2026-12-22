// Test stand-in for react-konva. jsdom has no 2D canvas context, so Konva cannot draw in
// tests; each Konva node renders as a <div data-konva="Type"> with its drawing props in
// data-* attributes (numbers and arrays as JSON) and Text content as text. Tests check what
// would be drawn and where; the real drawing is checked in the app.
import type { ReactNode } from "react";

type Props = Record<string, unknown> & { children?: ReactNode };

const SHOWN = [
  "name",
  "id",
  "width",
  "height",
  "points",
  "dash",
  "x",
  "y",
  "radius",
  "rotation",
  "stroke",
  "fill",
  "strokeWidth",
  "fontSize",
  "listening",
  "scaleX",
  "scaleY",
  "opacity",
  "offsetX",
  "offsetY",
  "align",
  "fontFamily",
] as const;

/** How many times each named node has rendered (React renders), for re-render checks. */
export const renderCounts = new Map<string, number>();

function node(type: string) {
  function KonvaNode({ children, ...props }: Props) {
    if (typeof props.name === "string") {
      renderCounts.set(props.name, (renderCounts.get(props.name) ?? 0) + 1);
    }
    const data: Record<string, string> = { "data-konva": type };
    for (const key of SHOWN) {
      const value = props[key];
      if (value !== undefined) {
        data[`data-${key.toLowerCase()}`] =
          typeof value === "string" ? value : JSON.stringify(value);
      }
    }
    const text = type === "Text" && typeof props.text === "string" ? props.text : null;
    const onClick = typeof props.onClick === "function" ? (props.onClick as () => void) : undefined;
    return (
      <div {...data} onClick={onClick}>
        {text}
        {children}
      </div>
    );
  }
  KonvaNode.displayName = `Konva${type}`;
  return KonvaNode;
}

export const Stage = node("Stage");
export const Layer = node("Layer");
export const Group = node("Group");
export const Line = node("Line");
export const Circle = node("Circle");
export const Rect = node("Rect");
export const Text = node("Text");
export const Image = node("Image");
