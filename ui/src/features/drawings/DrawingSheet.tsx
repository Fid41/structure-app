// The member drawing sheet (spec 26 step 2, unit 6.4a-2): the engine's scene in paper mm drawn
// black on white in both themes (the theme changes only the chrome around it). Every drawing
// item sits in a layer that does not listen; only bar labels hit-test (click: show the label).
// Fits the window when a drawing opens; wheel zooms at the cursor, a drag pans. The engine
// places every item and dimension text; this only maps paper mm to pixels. Unit 6.4b-2: a bar
// label or dimension figure dragged is moved (one command on release, shown where it was let
// go until the engine's drawing arrives); arrow keys nudge the picked one; clashes in red.
import { memo, useCallback, useMemo, useRef, useState } from "react";
import { Circle, Group, Layer, Line, Rect, Stage, Text } from "react-konva";
import { CLICK_SLOP_px } from "../canvas/usePanZoom";
import {
  fitTo,
  groupTransform,
  panBy,
  type ScreenPoint,
  type ViewTransform,
} from "../canvas/transform";
import { useCanvasColours } from "../canvas/useCanvasColours";
import { useElementSize } from "../canvas/useElementSize";
import type { Drawing, SheetItem } from "./drawingsStore";
import { itemAt, moveCommand, nudge, shifted, type Movable } from "./sheetEdits";
import {
  baselineFromTop,
  isLabel,
  layoutSheet,
  viewTitle,
  VIEW_TITLE_mm,
  type PlacedView,
} from "./sheetLayout";

/** Viewer values, not engineering values. */
const FIT_MARGIN_px = 16;
const MIN_SCALE_px_per_mm = 0.2;
const MAX_SCALE_px_per_mm = 60;
const WHEEL_FACTOR = 1.15;
const ANCHOR_SHARE = { start: 0, middle: 0.5, end: 1 } as const;
const WEIGHT_px: Record<string, number> = { concrete: 1.5, bar: 2, outline: 1 };
const DASH_mm = [1.5, 0.8];
const GRID_DASH_mm = [4, 1, 0.5, 1];
const FONT = '"Inter Variable", sans-serif'; // the bundled Inter (fontsource), as the PDF

interface Ink {
  paper: string;
  ink: string;
  clash: string; // a label with no clear place (listed in the drawing's warnings)
}

function readInk(): Ink {
  const style = getComputedStyle(document.documentElement);
  const token = (name: string) => style.getPropertyValue(name).trim();
  return {
    paper: token("--token-sheet-paper"),
    ink: token("--token-sheet-ink"),
    clash: token("--token-status-fail"),
  };
}

const clamp = (s: number) => Math.min(MAX_SCALE_px_per_mm, Math.max(MIN_SCALE_px_per_mm, s));

function zoomed(t: ViewTransform, at: ScreenPoint, factor: number): ViewTransform {
  const scale = clamp(t.scale * factor);
  const x = (at.x - t.tx) / t.scale;
  const y = (t.ty - at.y) / t.scale;
  return { scale, tx: at.x - scale * x, ty: at.y + scale * y };
}

const flat = (points: readonly (readonly [number, number])[]) => points.flat();

/** One item in its view's frame (paper mm, y up); texts flipped upright. */
function Item({ item, ink }: { item: SheetItem; ink: string }) {
  const common = { stroke: ink, strokeScaleEnabled: false, listening: false };
  switch (item.type) {
    case "polyline": {
      const dash = item.layer === "grid" ? GRID_DASH_mm : item.dashed ? DASH_mm : undefined;
      return (
        <Line
          {...common}
          points={flat(item.points)}
          closed={item.closed}
          dash={dash}
          strokeWidth={WEIGHT_px[item.layer] ?? 1}
        />
      );
    }
    case "circle":
      return (
        <Circle
          {...common}
          x={item.centre[0]}
          y={item.centre[1]}
          radius={item.radius_mm}
          fill={item.filled ? ink : undefined}
          strokeWidth={1}
        />
      );
    case "leader":
      return <Line {...common} points={flat(item.points)} strokeWidth={1} />;
    case "dimension":
      return (
        <>
          <Line {...common} points={flat(item.line)} strokeWidth={1} />
          {item.ticks.map((tick, k) => (
            <Line key={k} {...common} points={flat(tick)} strokeWidth={1} />
          ))}
          <Text
            text={item.text}
            x={item.text_at[0]}
            y={item.text_at[1]}
            fontSize={item.height_mm}
            fontFamily={FONT}
            fill={ink}
            scaleY={-1}
            rotation={item.text_angle_deg}
            offsetX={item.text_width_mm / 2}
            offsetY={(item.text_ascent_mm - item.text_descent_mm) / 2} // centre of the figure
            listening={false}
          />
        </>
      );
    case "text":
      return <SheetText item={item} fill={ink} />;
  }
}

type TextItem = Extract<SheetItem, { type: "text" }>;
type MoveBody = ReturnType<typeof moveCommand>;
type Shift = { item: string; dx: number; dy: number };

function SheetText(props: { item: TextItem; fill: string; onPick?: () => void }) {
  const { item } = props;
  return (
    <Text
      id={item.id}
      text={item.text}
      x={item.at[0]}
      y={item.at[1]}
      fontSize={item.height_mm}
      fontFamily={FONT}
      fill={props.fill}
      scaleY={-1}
      rotation={item.angle_deg}
      offsetX={item.width_mm * ANCHOR_SHARE[item.anchor]}
      offsetY={baselineFromTop(item.height_mm, item.ascent_mm, item.descent_mm)}
      listening={props.onPick !== undefined}
      onClick={props.onPick}
    />
  );
}

/** The views' drawing (not labels): memoised so a pan only moves its group. */
const ViewsDrawing = memo(function ViewsDrawing(props: {
  views: PlacedView[];
  ink: string;
  titleBaseline_mm: number;
}) {
  return props.views.map(({ view, dx, dy, title }) => (
    <Group key={view.id} name={`view:${view.id}`}>
      <Text
        text={viewTitle(view)}
        x={title.x}
        y={title.y}
        fontSize={VIEW_TITLE_mm}
        fontFamily={FONT}
        fontStyle="bold"
        fill={props.ink}
        scaleY={-1}
        offsetY={props.titleBaseline_mm}
        listening={false}
      />
      <Group x={dx} y={dy}>
        {view.items
          .filter((i) => !isLabel(i) && i.type !== "dimension")
          .map((item) => (
            <Item key={item.id} item={item} ink={props.ink} />
          ))}
      </Group>
    </Group>
  ));
});

interface SheetProps {
  drawing: Drawing;
  label: string | null; // the picked label or dimension
  onPick: (id: string) => void;
  onMove: (command: MoveBody) => Promise<boolean>;
}

export function DrawingSheet({ drawing, label, onPick, onMove }: SheetProps) {
  const box = useRef<HTMLDivElement>(null);
  const size = useElementSize(box);
  const accent = useCanvasColours().accent; // the picked label: chrome, follows the theme
  const ink = useMemo(() => readInk(), []); // the same in both themes
  const layout = useMemo(() => layoutSheet(drawing), [drawing]);
  // A pan/zoom belongs to the drawing and the sheet size it was made at: a newly opened drawing,
  // or the same one after the window or panels resize, shows fitted.
  const [view, setView] = useState<{ id: string; size: string; t: ViewTransform } | null>(null);
  const fitted = useMemo(() => fitTo(layout.paper, size, FIT_MARGIN_px), [layout, size]);
  const sizeKey = `${size.width}x${size.height}`;
  const t = view !== null && view.id === drawing.id && view.size === sizeKey ? view.t : fitted;
  const press = useRef<{ at: ScreenPoint; last: ScreenPoint; grab: Movable | null } | null>(null);
  const moved = useRef(false);
  const [drag, setDrag] = useState<Shift | null>(null);
  // A move sent and not yet back: shown where it was let go while its drawing is the one shown.
  const [held, setHeld] = useState<{ drawing: Drawing; shift: Shift } | null>(null);
  const shift = drag ?? (held !== null && held.drawing === drawing ? held.shift : null);
  const send = (item: Movable, delta: readonly [number, number]) => {
    setHeld({ drawing, shift: { item: item.id, dx: delta[0], dy: delta[1] } });
    void onMove(moveCommand(drawing, item, delta)).then((ok) => {
      if (!ok) setHeld(null);
    });
  };
  const paper = (p: ScreenPoint): [number, number] => [
    (p.x - t.tx) / t.scale,
    (t.ty - p.y) / t.scale,
  ];
  const pickedItem = layout.views
    .flatMap((v) => v.view.items)
    .find((i): i is Movable => i.id === label && (i.type === "text" || i.type === "dimension"));

  const local = (e: React.MouseEvent | React.WheelEvent): ScreenPoint => {
    const rect = e.currentTarget.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };
  const set = useCallback(
    (next: ViewTransform) => setView({ id: drawing.id, size: sizeKey, t: next }),
    [drawing, sizeKey],
  );
  const pick = (id: string) => {
    if (!moved.current) onPick(id);
  };

  return (
    <div
      ref={box}
      role="img"
      aria-label={`Drawing ${drawing.title}`}
      tabIndex={0}
      className="relative min-h-0 flex-1 cursor-grab overflow-hidden bg-bg"
      onKeyDown={(e) => {
        const delta = nudge(e.key, e.shiftKey);
        if (delta === null || pickedItem === undefined) return;
        e.preventDefault();
        send(pickedItem, delta);
      }}
      onWheel={(e) => set(zoomed(t, local(e), e.deltaY < 0 ? WHEEL_FACTOR : 1 / WHEEL_FACTOR))}
      onMouseDown={(e) => {
        const at = local(e);
        press.current = { at, last: at, grab: itemAt(layout.views, paper(at))?.item ?? null };
        moved.current = false;
      }}
      onMouseMove={(e) => {
        const p = press.current;
        if (p === null) return;
        const at = local(e);
        if (Math.hypot(at.x - p.at.x, at.y - p.at.y) > CLICK_SLOP_px) moved.current = true;
        if (moved.current && p.grab !== null) {
          const dx = (at.x - p.at.x) / t.scale;
          setDrag({ item: p.grab.id, dx, dy: (p.at.y - at.y) / t.scale });
        } else if (moved.current) set(panBy(t, at.x - p.last.x, at.y - p.last.y));
        p.last = at;
      }}
      onMouseUp={() => {
        const p = press.current;
        if (p?.grab && moved.current && drag !== null) send(p.grab, [drag.dx, drag.dy]);
        else if (p?.grab && !moved.current) onPick(p.grab.id);
        press.current = null;
        setDrag(null);
      }}
      onMouseLeave={() => {
        press.current = null;
        setDrag(null);
      }}
      onDoubleClick={() => setView(null)}
    >
      {size.width > 0 && (
        <Stage width={size.width} height={size.height}>
          <Layer name="sheet" listening={false}>
            <Group name="sheet-paper" {...groupTransform(t)}>
              <Rect
                x={layout.paper.min_x_mm}
                y={layout.paper.min_y_mm}
                width={layout.paper.max_x_mm - layout.paper.min_x_mm}
                height={layout.paper.max_y_mm - layout.paper.min_y_mm}
                fill={ink.paper}
                listening={false}
              />
              <ViewsDrawing
                views={layout.views}
                ink={ink.ink}
                titleBaseline_mm={layout.titleBaselineFromTop_mm}
              />
            </Group>
          </Layer>
          <Layer name="labels">
            <Group {...groupTransform(t)}>
              {layout.views.map(({ view, dx, dy }) => (
                <Group key={view.id} x={dx} y={dy}>
                  {view.items
                    .filter((i): i is Movable => isLabel(i) || i.type === "dimension")
                    .map((raw) => {
                      const item =
                        shift?.item === raw.id ? shifted(raw, [shift.dx, shift.dy]) : raw;
                      const fill = item.id === label ? accent : item.clash ? ink.clash : ink.ink;
                      return item.type === "text" ? (
                        <SheetText
                          key={item.id}
                          item={item}
                          fill={fill}
                          onPick={() => pick(item.id)}
                        />
                      ) : (
                        <Item key={item.id} item={item} ink={fill} />
                      );
                    })}
                </Group>
              ))}
            </Group>
          </Layer>
        </Stage>
      )}
      <button
        type="button"
        className="absolute right-2 top-2 rounded border border-border bg-surface px-2 py-1 text-xs"
        onClick={() => setView(null)}
      >
        Fit to window
      </button>
    </div>
  );
}
