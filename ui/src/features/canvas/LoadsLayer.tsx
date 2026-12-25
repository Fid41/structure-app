// Loads on the plan (spec 14 step 2c), on the Loads tab: the engine's load text on each slab
// (under the slab's own label, only where the slab is wide enough on screen to hold it), a
// band along each loaded beam with its text, an arrow with the value at each point load, and
// a faint hatch over slabs without an imposed load. The load-type filter picks which of the
// engine's texts is drawn. Slab text goes below the slab label's last (wrapped) line; a point
// load's value takes the first free place round its arrow (short, then long arrow), clear of the element labels and
// their status glyphs and of the other load texts, and is hidden when none is free. Positions are the engine's world points mapped to the screen;
// nothing is summed or rounded here.
import { Group, Line, Text } from "react-konva";
import type { components } from "../../api/generated/schema";
import type { LoadFilter } from "../shell/layoutStore";
import {
  CHAR_WIDTH_ratio,
  ELEMENT_LABEL_FONT_px,
  FONT_FAMILY,
  labelBoxes,
  type IssueMarks,
  type LabelItem,
} from "./ElementLayer";
import { centredBox, firstFree, type Box } from "./labelSpace";
import type { SlabPlan } from "./placement";
import { screenRotation, worldToScreen, type ViewTransform } from "./transform";
import type { CanvasColours } from "./useCanvasColours";

type LoadsPlan = components["schemas"]["LoadsPlanOut"];

const BAND_WIDTH_px = 8;
const BAND_OPACITY = 0.35;
const HATCH_SPACING_px = 12;
const HATCH_OPACITY = 0.35;
const ARROW_px = 18; // shaft length, drawn from the upper left onto the point
const ARROW_LONG_px = 36; // second ring: a longer arrow, the value further out
const ARROW_HEAD_px = 5;
const LOAD_TEXT_GAP_px = 3; // between the slab label's last line and the load text
// Arrow directions tried in turn (screen: x right, y down): upper left, upper right, lower
// right, lower left, first with the short arrow, then with the long one. The value sits
// beyond the arrow's tail.
const ARROW_DIRECTIONS: readonly [number, number][] = [
  [-1, -1],
  [1, -1],
  [1, 1],
  [-1, 1],
];
const BEAM_TEXT_GAP_px = BAND_WIDTH_px / 2 + ELEMENT_LABEL_FONT_px; // on the band's lower side

/** The text shown for the filter (the engine's), or null. */
function textFor(texts: LoadsPlan["slabs"][number]["texts"], filter: LoadFilter): string | null {
  return texts[filter] ?? null;
}

/** Wide enough on screen for the text (readable size cutoff). */
function fits(polygon: readonly { x: number; y: number }[], text: string): boolean {
  const xs = polygon.map((p) => p.x);
  return (
    Math.max(...xs) - Math.min(...xs) >= text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio
  );
}

function Hatch({ points, colour }: { points: { x: number; y: number }[]; colour: string }) {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const lines = [];
  // 45° lines across the slab's screen box, clipped to its outline
  for (let c = x0 - (y1 - y0); c <= x1; c += HATCH_SPACING_px)
    lines.push(
      <Line key={c} points={[c, y1, c + (y1 - y0), y0]} stroke={colour} strokeWidth={1} />,
    );
  return (
    <Group
      name="no-imposed-hatch"
      opacity={HATCH_OPACITY}
      listening={false}
      clipFunc={(ctx) => {
        ctx.beginPath();
        points.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
        ctx.closePath();
      }}
    >
      {lines}
    </Group>
  );
}

const textWidth = (text: string) => text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio;

export function LoadsLayer({
  plan,
  slabs,
  storeyId,
  filter,
  transform,
  colours,
  labels,
  marks,
}: {
  plan: LoadsPlan;
  /** The element labels drawn on this storey (their screen places). */
  labels: readonly LabelItem[];
  marks: IssueMarks;
  /** The shown storey's slabs (their outlines). */
  slabs: readonly SlabPlan[];
  storeyId: string;
  filter: LoadFilter;
  transform: ViewTransform;
  colours: CanvasColours;
}) {
  const outline = new Map(slabs.map((s) => [s.id, s.polygon]));
  const label = { fontSize: ELEMENT_LABEL_FONT_px, fontFamily: FONT_FAMILY, listening: false };
  const slabItems = plan.slabs
    .filter((s) => s.storey_id === storeyId)
    .flatMap((s) => {
      const polygon = outline.get(s.slab_id);
      if (!polygon) return [];
      const screen = polygon.map((p) => worldToScreen(transform, p));
      const text = textFor(s.texts, filter);
      const at = worldToScreen(transform, s.label_point);
      // below the slab label's last line (the label wraps in its text box)
      const own = labels.find((l) => l.name === "element-label" && l.plan.id === s.slab_id);
      const top =
        own === undefined
          ? at.y
          : own.y -
            ELEMENT_LABEL_FONT_px / 2 +
            ELEMENT_LABEL_FONT_px + // labels are one line (plan-label cleanup)
            LOAD_TEXT_GAP_px;
      return [{ s, screen, text: text !== null && fits(screen, text) ? text : null, at, top }];
    });
  const font = ELEMENT_LABEL_FONT_px;
  const taken: Box[] = [
    ...labelBoxes(labels, marks),
    ...slabItems.flatMap(({ text, at, top }) =>
      text === null ? [] : [centredBox(at.x, top + font / 2, textWidth(text), font)],
    ),
  ];
  const points = plan.points
    .filter((p) => p.storey_id === storeyId && (filter === "all" || p.load_type === filter))
    .map((p) => {
      const at = worldToScreen(transform, p.at);
      const places = [ARROW_px, ARROW_LONG_px].flatMap((length) =>
        ARROW_DIRECTIONS.map(([dx, dy]) => {
          const tail = { x: at.x + dx * length, y: at.y + dy * length };
          const centre = { x: tail.x, y: tail.y + dy * font };
          return { tail, centre, box: centredBox(centre.x, centre.y, textWidth(p.text), font) };
        }),
      );
      const free = firstFree(places, taken);
      if (free !== null) taken.push(free.box);
      return { p, at, place: free ?? places[0], showText: free !== null };
    });
  return (
    <Group name="loads" listening={false}>
      {slabItems
        .filter(({ s }) => !s.has_imposed)
        .map(({ s, screen }) => (
          <Hatch key={`hatch-${s.slab_id}`} points={screen} colour={colours.grid} />
        ))}
      {slabItems.map(({ s, text, at, top }) =>
        text === null ? null : (
          <Text
            key={`slab-${s.slab_id}`}
            name="slab-load-text"
            id={s.slab_id}
            text={text}
            x={at.x}
            y={top}
            offsetX={(text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio) / 2}
            fill={colours.accentText}
            {...label}
          />
        ),
      )}
      {plan.beams
        .filter((b) => b.storey_id === storeyId)
        .map((b) => {
          const text = textFor(b.texts, filter);
          if (text === null) return null;
          const a = worldToScreen(transform, b.start);
          const e = worldToScreen(transform, b.end);
          const rotation = screenRotation(b.text_angle_deg);
          const angle = (rotation * Math.PI) / 180;
          return (
            <Group key={`beam-${b.beam_id}`} name="beam-load" id={b.beam_id}>
              <Line
                points={[a.x, a.y, e.x, e.y]}
                stroke={colours.accent}
                strokeWidth={BAND_WIDTH_px}
                opacity={BAND_OPACITY}
                listening={false}
              />
              <Text
                name="beam-load-text"
                text={text}
                x={(a.x + e.x) / 2 - Math.sin(angle) * BEAM_TEXT_GAP_px}
                y={(a.y + e.y) / 2 + Math.cos(angle) * BEAM_TEXT_GAP_px}
                offsetX={(text.length * ELEMENT_LABEL_FONT_px * CHAR_WIDTH_ratio) / 2}
                rotation={rotation}
                fill={colours.accentText}
                {...label}
              />
            </Group>
          );
        })}
      {points.map(({ p, at, place, showText }) => {
        const tail = place?.tail ?? at;
        const head = ARROW_HEAD_px;
        // the arrow head points back along the shaft (two short strokes from the point)
        const dx = Math.sign(tail.x - at.x);
        const dy = Math.sign(tail.y - at.y);
        return (
          <Group key={`point-${p.load_id}`} name="point-load" id={p.load_id}>
            <Line
              points={[tail.x, tail.y, at.x, at.y]}
              stroke={colours.accent}
              strokeWidth={2}
              listening={false}
            />
            <Line
              points={[at.x + dx * head, at.y, at.x, at.y, at.x, at.y + dy * head]}
              stroke={colours.accent}
              strokeWidth={2}
              listening={false}
            />
            {showText && place && (
              <Text
                name="point-load-text"
                text={p.text}
                x={place.centre.x}
                y={place.centre.y - font / 2}
                offsetX={textWidth(p.text) / 2}
                fill={colours.accentText}
                {...label}
              />
            )}
          </Group>
        );
      })}
    </Group>
  );
}
