// Elements on the plan (spec 09 step 4b; spec 10 steps 2b, 3b, 4b). Foundation footprints
// (lowest storey, dashed, nominal until design) and slabs (a light fill of their panel) are
// drawn first, under everything, then beams, walls and columns. Outlines are
// drawn in world mm
// inside one group that carries the screen transform, so panning and zooming change only
// the group's position and scale: the shapes are not rebuilt or re-rendered (memoised on
// their data). Lines keep a constant on-screen width. Labels are few and stay a fixed size
// on screen, so they are placed in screen pixels from the engine's label points.
// Elements in the model check (spec 12 step 2) get a red (error) or amber (warning) outline
// and a ✗ / ⚠ badge before their label (never colour alone); a selected element keeps its
// selection outline on top.
import { memo } from "react";
import { Circle, Group, Line, Text } from "react-konva";
import {
  NO_PLANS,
  type BeamPlan,
  type ColumnPlan,
  type WallPlan,
  type FoundationPlan,
  type ElementStatus,
  type SlabPlan,
  type StoreyPlans,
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
import { centredBox, type Box } from "./labelSpace";
import { SEVERITY_GLYPH, type Severity } from "../validation/issueView";

export const ELEMENT_STROKE_px = 2;
export const ELEMENT_LABEL_FONT_px = 11;
const LABEL_GAP_px = 6; // label clear of the outline
const LABEL_LINE_px = 400; // one-line text box, centred on the label point (no wrapping)
export const FONT_FAMILY = "IBM Plex Sans, ui-sans-serif, sans-serif";

const flat = (points: readonly WorldPoint[]) => points.flatMap((p) => [p.x_mm, p.y_mm]);
// Slab fill strength (display values): light, so beams and grid lines read over it.
const SLAB_OPACITY = 0.12;
const SLAB_SELECTED_OPACITY = 0.3;

export type IssueMarks = ReadonlyMap<string, Severity>;
const NO_MARKS: IssueMarks = new Map();
export const BADGE_GAP_px = 4; // badge clear of the label text
export const CHAR_WIDTH_ratio = 0.55; // label width estimate (display only): font size × chars

function issueColour(severity: Severity, colours: CanvasColours, text = false): string {
  const tone = text ? colours.statusText : colours.status;
  return severity === "error" ? tone.fail : tone.out_of_date;
}

/** Outline colour and width: selection on top, then the model check mark, else `normal`. */
function outlineOf(
  id: string,
  selected: ReadonlySet<string>,
  marks: IssueMarks,
  colours: CanvasColours,
  normal: { stroke: string | undefined; width: number },
): { stroke: string | undefined; width: number } {
  if (selected.has(id)) return { stroke: colours.accent, width: ELEMENT_STROKE_px };
  const severity = marks.get(id);
  if (severity !== undefined)
    return { stroke: issueColour(severity, colours), width: ELEMENT_STROKE_px };
  return normal;
}

function statusColour(status: ElementStatus, colours: CanvasColours, text = false): string {
  if (text) return statusColour(status, { ...colours, status: colours.statusText });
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
  marks,
  colours,
}: {
  plans: StoreyPlans;
  selected: ReadonlySet<string>;
  marks: IssueMarks;
  colours: CanvasColours;
}) {
  const edge = (id: string, stroke: string | undefined, width: number) =>
    outlineOf(id, selected, marks, colours, { stroke, width });
  return (
    <>
      {plans.slabs.map((s) => {
        if (s.polygon === null) return null;
        const line = edge(s.id, undefined, 0);
        return (
          <Line
            key={s.id}
            name="slab"
            id={s.id}
            points={flat(s.polygon)}
            closed
            fill={statusColour(s.status, colours)}
            opacity={selected.has(s.id) ? SLAB_SELECTED_OPACITY : SLAB_OPACITY}
            stroke={line.stroke}
            strokeWidth={line.width}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        );
      })}
      {plans.beams.map((b) => {
        const line = edge(b.id, statusColour(b.status, colours), 1);
        return (
          <Line
            key={b.id}
            name="beam"
            id={b.id}
            points={flat(b.outline)}
            closed
            fill={colours.background}
            stroke={line.stroke}
            strokeWidth={line.width}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        );
      })}
      {plans.walls.flatMap((w) => {
        const line = edge(w.id, colours.text, 1);
        return w.outlines.map((outline, i) => (
          <Line
            key={`${w.id}-${String(i)}`}
            name="wall"
            id={w.id}
            points={flat(outline)}
            closed
            fill={statusColour(w.status, colours)}
            stroke={line.stroke}
            strokeWidth={line.width}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        ));
      })}
      {plans.columns.map((c) => {
        const line = edge(c.id, colours.text, 1);
        return (
          <Line
            key={c.id}
            name="column"
            id={c.id}
            points={flat(c.outline)}
            closed
            fill={statusColour(c.status, colours)}
            stroke={line.stroke}
            strokeWidth={line.width}
            strokeScaleEnabled={false}
            listening={false}
            perfectDrawEnabled={false}
          />
        );
      })}
    </>
  );
});

// Where an element's label sits (screen pixels): columns their name above the outline and
// their size below it; beams and walls along the member, on its upper side; slabs and
// footings at the engine's label point. The text itself is chosen by planLabels.ts (by zoom).
interface Anchor {
  label: (text: string) => LabelItem;
  size: (text: string) => LabelItem;
}

export interface LabelItem {
  key: string;
  name: "element-label" | "element-size";
  text: string;
  x: number;
  y: number;
  rotation: number;
  plan: { id: string; status: ElementStatus };
}

export function labelAnchor(
  plan: ColumnPlan | BeamPlan | WallPlan | SlabPlan | FoundationPlan,
  t: ViewTransform,
): Anchor {
  const at = (x: number, y: number, rotation: number) => ({
    label: (text: string): LabelItem => ({
      key: plan.id, name: "element-label", text, x, y, rotation, plan,
    }),
    size: (text: string): LabelItem => ({
      key: `${plan.id}-size`, name: "element-size", text, x, y, rotation, plan,
    }),
  }); // prettier-ignore
  if ("centre" in plan) {
    const corners = plan.outline.map((p) => worldToScreen(t, p));
    const top = Math.min(...corners.map((p) => p.y));
    const bottom = Math.max(...corners.map((p) => p.y));
    const centre = worldToScreen(t, plan.centre);
    const half = ELEMENT_LABEL_FONT_px / 2;
    return {
      label: at(centre.x, top - LABEL_GAP_px - half, 0).label,
      size: at(centre.x, bottom + LABEL_GAP_px + half, 0).size,
    };
  }
  if ("outlines" in plan && "supports" in plan) {
    const p = worldToScreen(t, plan.label_point);
    return at(p.x, p.y, screenRotation(plan.text_angle_deg));
  }
  if ("polygon" in plan) {
    const p = worldToScreen(t, plan.label_point ?? { x_mm: 0, y_mm: 0 });
    return at(p.x, p.y, 0);
  }
  const width_mm = "b_mm" in plan ? plan.b_mm : plan.thickness_mm;
  const along = labelAlong(plan, width_mm, t);
  return at(along.x, along.y, along.rotation);
}

// Beams and walls: their label point and text angle from the engine.
interface LinearPlan {
  id: string;
  label_text: string;
  size_text: string;
  note_text: string | null;
  status: ElementStatus;
  label_point: WorldPoint;
  text_angle_deg: number;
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

/** The screen boxes of the labels and, where the model check marks the element, its glyph. */
export function labelBoxes(items: readonly LabelItem[], marks: IssueMarks): Box[] {
  return items.map((item) => {
    const font = ELEMENT_LABEL_FONT_px;
    const text = item.text.length * font * CHAR_WIDTH_ratio;
    const badge =
      marks.has(item.plan.id) && item.name === "element-label" ? font + BADGE_GAP_px : 0;
    // one line centred on (x, y); the glyph before the text
    return centredBox(item.x, item.y, text + 2 * badge, font, item.rotation);
  });
}

function Labels({
  labels,
  colours,
  marks,
}: {
  labels: readonly LabelItem[];
  colours: CanvasColours;
  marks: IssueMarks;
}) {
  return (
    <Group name="element-labels" listening={false}>
      {labels.map(({ key, name, text, plan, x, y, rotation }) => (
        <Text
          key={key}
          name={name}
          text={text}
          x={x}
          y={y}
          width={LABEL_LINE_px}
          offsetX={LABEL_LINE_px / 2}
          offsetY={ELEMENT_LABEL_FONT_px / 2}
          align="center"
          wrap="none"
          rotation={rotation}
          fontSize={ELEMENT_LABEL_FONT_px}
          fontFamily={FONT_FAMILY}
          fill={
            name === "element-size" || plan.status === "not_designed"
              ? colours.text
              : statusColour(plan.status, colours, true)
          }
          listening={false}
        />
      ))}
      {labels.map(({ key, name, text, plan, x, y, rotation }) => {
        const severity = marks.get(plan.id);
        if (severity === undefined || name !== "element-label") return null;
        // Just before the (centred) label text, along the label's direction.
        const back = (text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio) / 2 + BADGE_GAP_px;
        const angle = (rotation * Math.PI) / 180;
        return (
          <Text
            key={`${key}-issue`}
            name="issue-badge"
            id={plan.id}
            text={SEVERITY_GLYPH[severity]}
            x={x - Math.cos(angle) * back}
            y={y - Math.sin(angle) * back}
            offsetX={ELEMENT_LABEL_FONT_px}
            offsetY={ELEMENT_LABEL_FONT_px / 2}
            rotation={rotation}
            fontSize={ELEMENT_LABEL_FONT_px}
            fontFamily={FONT_FAMILY}
            fontStyle="bold"
            fill={issueColour(severity, colours, true)}
            listening={false}
          />
        );
      })}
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
  marks,
}: {
  plans: StoreyPlans;
  transform: ViewTransform;
  colours: CanvasColours;
  selected: ReadonlySet<string>;
  marks: IssueMarks;
}) {
  return (
    <Group name="footprints" listening={false}>
      {plans.foundations.flatMap((f) => {
        const line = outlineOf(f.id, selected, marks, colours, {
          stroke: statusColour(f.status, colours),
          width: 1,
        });
        return f.outlines.map((outline, i) => (
          <Line
            key={`${f.id}-${String(i)}`}
            name="footprint"
            id={f.id}
            points={outline.flatMap((p) => {
              const at = worldToScreen(transform, p);
              return [at.x, at.y];
            })}
            closed
            stroke={line.stroke}
            strokeWidth={line.width}
            dash={FOOTPRINT_DASH_px}
            listening={false}
          />
        ));
      })}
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
  marks = NO_MARKS,
  labels = [],
}: {
  /** Extra segments (dev performance page). */
  segments: readonly ElementSegment[];
  transform: ViewTransform;
  colours: CanvasColours;
  plans?: StoreyPlans;
  selected?: ReadonlySet<string>;
  /** The labels to draw at this zoom (planLabels.ts). */
  labels?: readonly LabelItem[];
  /** Elements in the model check on this storey (spec 12 step 2). */
  marks?: IssueMarks;
}) {
  return (
    <>
      <Footprints
        plans={plans}
        transform={transform}
        colours={colours}
        selected={selected}
        marks={marks}
      />
      <Group name="world" {...groupTransform(transform)} listening={false}>
        <SegmentShapes segments={segments} stroke={colours.text} />
        <ModelShapes plans={plans} selected={selected} marks={marks} colours={colours} />
      </Group>
      <FreeEnds plans={plans} transform={transform} colours={colours} selected={selected} />
      <Labels labels={labels} colours={colours} marks={marks} />
    </>
  );
}
