// Elements on the plan (spec 09 step 4b; spec 10 steps 2b, 3b, 4b). Foundation footprints
// (lowest storey, dashed, nominal until design) and slabs (a light fill of their panel) are
// drawn first, under everything, then beams, walls and columns. Outlines are
// drawn in world mm
// inside one group that carries the screen transform, so panning and zooming change only
// the group's position and scale: the shapes are not rebuilt or re-rendered (memoised on
// their data). Lines keep a constant on-screen width. Labels are few and stay a fixed size
// on screen, so they are placed in screen pixels from the engine's label points.
import { memo } from "react";
import { Circle, Group, Line, Text } from "react-konva";
import { foundationLabel } from "./foundations";
import {
  NO_PLANS,
  elementLabel,
  type ColumnPlan,
  type FoundationPlan,
  type ElementStatus,
  type SlabPlan,
  type StoreyPlans,
  type WallPlan,
} from "./placement";
import type { ElementSegment } from "./snapping";
import {
  groupTransform,
  screenRotation,
  worldToScreen,
  type ViewTransform,
  type WorldPoint,
} from "./transform";
import type { CanvasColours } from "./useCanvasColours";

export const ELEMENT_STROKE_px = 2;
export const ELEMENT_LABEL_FONT_px = 11;
const LABEL_GAP_px = 6; // label clear of the outline
const LABEL_BOX_px = 80; // text box width, centred on the label point
const FONT_FAMILY = "Inter Variable, ui-sans-serif, sans-serif";

const flat = (points: readonly WorldPoint[]) => points.flatMap((p) => [p.x_mm, p.y_mm]);
// Slab fill strength (display values): light, so beams and grid lines read over it.
const SLAB_OPACITY = 0.12;
const SLAB_SELECTED_OPACITY = 0.3;

function statusColour(status: ElementStatus, colours: CanvasColours): string {
  if (status === "pass") return colours.status.pass;
  if (status === "fail" || status === "override_fail") return colours.status.fail;
  if (status === "out_of_date") return colours.status.out_of_date;
  return colours.status.not_designed;
}

const SegmentShapes = memo(function SegmentShapes({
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

const ModelShapes = memo(function ModelShapes({
  plans,
  selected,
  colours,
}: {
  plans: StoreyPlans;
  selected: ReadonlySet<string>;
  colours: CanvasColours;
}) {
  const edge = (id: string, status: ElementStatus) =>
    selected.has(id) ? colours.accent : statusColour(status, colours);
  return (
    <>
      {plans.slabs.map((s) =>
        s.polygon === null ? null : (
          <Line
            key={s.id}
            name="slab"
            id={s.id}
            points={flat(s.polygon)}
            closed
            fill={statusColour(s.status, colours)}
            opacity={selected.has(s.id) ? SLAB_SELECTED_OPACITY : SLAB_OPACITY}
            stroke={selected.has(s.id) ? colours.accent : undefined}
            strokeWidth={selected.has(s.id) ? ELEMENT_STROKE_px : 0}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        ),
      )}
      {plans.beams.map((b) => (
        <Line
          key={b.id}
          name="beam"
          id={b.id}
          points={flat(b.outline)}
          closed
          fill={colours.background}
          stroke={edge(b.id, b.status)}
          strokeWidth={selected.has(b.id) ? ELEMENT_STROKE_px : 1}
          strokeScaleEnabled={false}
          listening={false}
          perfectDrawEnabled={false}
        />
      ))}
      {plans.walls.flatMap((w) =>
        w.outlines.map((outline, i) => (
          <Line
            key={`${w.id}-${String(i)}`}
            name="wall"
            id={w.id}
            points={flat(outline)}
            closed
            fill={statusColour(w.status, colours)}
            stroke={selected.has(w.id) ? colours.accent : colours.text}
            strokeWidth={selected.has(w.id) ? ELEMENT_STROKE_px : 1}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        )),
      )}
      {plans.columns.map((c) => (
        <Line
          key={c.id}
          name="column"
          id={c.id}
          points={flat(c.outline)}
          closed
          fill={statusColour(c.status, colours)}
          stroke={selected.has(c.id) ? colours.accent : colours.text}
          strokeWidth={selected.has(c.id) ? ELEMENT_STROKE_px : 1}
          strokeScaleEnabled={false}
          listening={false}
          perfectDrawEnabled={false}
        />
      ))}
    </>
  );
});

// Columns: the label above the outline, the size below it. Beams: "B1 230×450" along the
// beam, on its upper side. All text is the engine's (label_text, size_text).
function columnLabels(c: ColumnPlan, t: ViewTransform, showSizes: boolean) {
  const corners = c.outline.map((p) => worldToScreen(t, p));
  const top = Math.min(...corners.map((p) => p.y));
  const bottom = Math.max(...corners.map((p) => p.y));
  const centre = worldToScreen(t, c.centre);
  const half = ELEMENT_LABEL_FONT_px / 2;
  const label = {
    key: c.id,
    name: "element-label",
    text: elementLabel(c),
    x: centre.x,
    y: top - LABEL_GAP_px - half,
    rotation: 0,
    plan: c,
  };
  if (!showSizes) return [label];
  const size = {
    key: `${c.id}-size`,
    name: "element-size",
    text: c.size_text,
    x: centre.x,
    y: bottom + LABEL_GAP_px + half,
    rotation: 0,
    plan: c,
  };
  return [label, size];
}

// Beams and walls: label, size and note along the member; slabs: at the engine's label
// point, level.
interface LinearPlan {
  id: string;
  label_text: string;
  size_text: string;
  note_text: string | null;
  status: ElementStatus;
  label_point: WorldPoint;
  text_angle_deg: number;
}

function linearLabel(m: LinearPlan, width_mm: number, t: ViewTransform, showSizes: boolean) {
  const parts = [elementLabel(m), showSizes ? m.size_text : null, m.note_text];
  const text = parts.filter((part) => part !== null).join(" ");
  return { key: m.id, name: "element-label", text, ...labelAlong(m, width_mm, t), plan: m };
}

function slabLabel(s: SlabPlan, t: ViewTransform, showSizes: boolean) {
  if (s.label_point === null) return [];
  const at = worldToScreen(t, s.label_point);
  // "S5 150 (cant.)" for a cantilever slab; "S1 150 two-way" otherwise.
  const parts = [elementLabel(s), showSizes ? s.size_text : null, s.note_text ?? s.type_text];
  const text = parts.filter((part) => part !== null).join(" ");
  return [{ key: s.id, name: "element-label", text, x: at.x, y: at.y, rotation: 0, plan: s }];
}

/** "F1 pad (not sized)" at the engine's label point, turned with the footprint. */
function footprintLabel(f: FoundationPlan, t: ViewTransform) {
  const at = worldToScreen(t, f.label_point);
  return {
    key: f.id,
    name: "element-label",
    text: foundationLabel(elementLabel(f), f),
    x: at.x,
    y: at.y,
    rotation: screenRotation(f.text_angle_deg),
    plan: f,
  };
}

function wallLabel(w: WallPlan, t: ViewTransform, showSizes: boolean) {
  return linearLabel(w, w.thickness_mm, t, showSizes);
}

function labelAlong(m: LinearPlan, width_mm: number, t: ViewTransform) {
  const at = worldToScreen(t, m.label_point);
  const angle = (m.text_angle_deg * Math.PI) / 180;
  // Clear of the member on its upper side (screen y down): half the drawn width plus a gap.
  const clear = (width_mm * t.scale) / 2 + LABEL_GAP_px + ELEMENT_LABEL_FONT_px / 2;
  return {
    x: at.x - Math.sin(angle) * clear,
    y: at.y - Math.cos(angle) * clear,
    rotation: screenRotation(m.text_angle_deg),
  };
}

function Labels({
  plans,
  transform,
  colours,
  showSizes,
}: {
  plans: StoreyPlans;
  transform: ViewTransform;
  colours: CanvasColours;
  showSizes: boolean;
}) {
  const items = [
    ...plans.foundations.map((f) => footprintLabel(f, transform)),
    ...plans.columns.flatMap((c) => columnLabels(c, transform, showSizes)),
    ...plans.slabs.flatMap((s) => slabLabel(s, transform, showSizes)),
    ...plans.beams.map((b) => linearLabel(b, b.b_mm, transform, showSizes)),
    ...plans.walls.map((w) => wallLabel(w, transform, showSizes)),
  ];
  return (
    <Group name="element-labels" listening={false}>
      {items.map(({ key, name, text, plan, x, y, rotation }) => (
        <Text
          key={key}
          name={name}
          text={text}
          x={x}
          y={y}
          width={LABEL_BOX_px}
          offsetX={LABEL_BOX_px / 2}
          offsetY={ELEMENT_LABEL_FONT_px / 2}
          align="center"
          rotation={rotation}
          fontSize={ELEMENT_LABEL_FONT_px}
          fontFamily={FONT_FAMILY}
          fill={
            name === "element-size" || plan.status === "not_designed"
              ? colours.text
              : statusColour(plan.status, colours)
          }
          listening={false}
        />
      ))}
    </Group>
  );
}

/** Dash of a nominal footprint, in screen pixels (display value). */
export const FOOTPRINT_DASH_px = [8, 4];

/** Foundation footprints, dashed: drawn in screen pixels so the dash keeps its size at any
 * zoom (few shapes). Status colour, accent when selected. */
function Footprints({
  plans,
  transform,
  colours,
  selected,
}: {
  plans: StoreyPlans;
  transform: ViewTransform;
  colours: CanvasColours;
  selected: ReadonlySet<string>;
}) {
  return (
    <Group name="footprints" listening={false}>
      {plans.foundations.flatMap((f) =>
        f.outlines.map((outline, i) => (
          <Line
            key={`${f.id}-${String(i)}`}
            name="footprint"
            id={f.id}
            points={outline.flatMap((p) => {
              const at = worldToScreen(transform, p);
              return [at.x, at.y];
            })}
            closed
            stroke={selected.has(f.id) ? colours.accent : statusColour(f.status, colours)}
            strokeWidth={selected.has(f.id) ? ELEMENT_STROKE_px : 1}
            dash={FOOTPRINT_DASH_px}
            listening={false}
          />
        )),
      )}
    </Group>
  );
}

/** Radius of the open circle at a cantilever's free end, in screen pixels. */
export const FREE_END_MARKER_px = 4;

/** An open circle at each cantilever tip (engine `free_end`), screen size. */
function FreeEnds({
  plans,
  transform,
  colours,
  selected,
}: {
  plans: StoreyPlans;
  transform: ViewTransform;
  colours: CanvasColours;
  selected: ReadonlySet<string>;
}) {
  return (
    <Group name="free-ends" listening={false}>
      {plans.beams.map((b) => {
        if (b.free_end === null) return null;
        const at = worldToScreen(transform, b.free_end);
        return (
          <Circle
            key={b.id}
            name="free-end"
            x={at.x}
            y={at.y}
            radius={FREE_END_MARKER_px}
            stroke={selected.has(b.id) ? colours.accent : colours.text}
            strokeWidth={1.5}
            fill={colours.background}
            listening={false}
          />
        );
      })}
    </Group>
  );
}

const NONE_SELECTED: ReadonlySet<string> = new Set();

export function ElementLayer({
  segments,
  transform,
  colours,
  plans = NO_PLANS,
  selected = NONE_SELECTED,
  showSizes = true,
}: {
  /** Extra segments (dev performance page). */
  segments: readonly ElementSegment[];
  transform: ViewTransform;
  colours: CanvasColours;
  plans?: StoreyPlans;
  selected?: ReadonlySet<string>;
  /** Print the section sizes (toolbar toggle). */
  showSizes?: boolean;
}) {
  return (
    <>
      <Footprints plans={plans} transform={transform} colours={colours} selected={selected} />
      <Group name="world" {...groupTransform(transform)} listening={false}>
        <SegmentShapes segments={segments} stroke={colours.text} />
        <ModelShapes plans={plans} selected={selected} colours={colours} />
      </Group>
      <FreeEnds plans={plans} transform={transform} colours={colours} selected={selected} />
      <Labels plans={plans} transform={transform} colours={colours} showSizes={showSizes} />
    </>
  );
}
