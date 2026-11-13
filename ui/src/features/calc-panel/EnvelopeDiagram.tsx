// SVG envelope diagram (BMD or SFD). Plots the engine's points and prints the engine's peak
// labels: the only arithmetic here maps x and values to pixels (spec 05 step 3).

export interface EnvelopePoint {
  x_m: number;
  max: number;
  min: number;
}

export interface EnvelopeLabel {
  x_m: number;
  value: number;
  text: string;
}

export interface EnvelopeDiagramProps {
  title: string;
  /** One list per span, so the curve breaks (jumps) at the supports. */
  segments: EnvelopePoint[][];
  labels: EnvelopeLabel[];
  /** true for the BMD: positive (sagging) drawn below the beam line, on the tension side. */
  positiveDown: boolean;
}

const WIDTH = 320;
const HEIGHT = 132;
const PAD_X = 8;
const BASELINE_Y = HEIGHT / 2;
const AMPLITUDE = 36; // px from the beam line to the largest value
const LABEL_GAP = 4;
const LINE_HEIGHT = 9;
const EDGE_ZONE = 48; // labels this close to an end are anchored to the edge

export function EnvelopeDiagram({ title, segments, labels, positiveDown }: EnvelopeDiagramProps) {
  const points = segments.flat();
  const first = points[0];
  const last = points[points.length - 1];
  if (!first || !last) return null;
  const xStart = first.x_m;
  const length = last.x_m - xStart || 1;
  const largest =
    Math.max(
      ...points.flatMap((p) => [Math.abs(p.max), Math.abs(p.min)]),
      ...labels.map((l) => Math.abs(l.value)),
    ) || 1;
  const sign = positiveDown ? 1 : -1;
  const px = (x: number) => PAD_X + ((x - xStart) / length) * (WIDTH - 2 * PAD_X);
  const py = (v: number) => BASELINE_Y + sign * (v / largest) * AMPLITUDE;
  const supports = [...segments.map((s) => s[0]?.x_m), last.x_m].filter(
    (x): x is number => x !== undefined,
  );

  function area(segment: EnvelopePoint[], key: "max" | "min"): string {
    const head = segment[0];
    const tail = segment[segment.length - 1];
    if (!head || !tail) return "";
    const curve = segment.map((p) => `${px(p.x_m)},${py(p[key])}`);
    return [`${px(head.x_m)},${BASELINE_Y}`, ...curve, `${px(tail.x_m)},${BASELINE_Y}`].join(" ");
  }

  const description = `${title}: ${labels.map((l) => l.text).join("; ") || "no peaks"}`;
  return (
    <figure className="flex flex-col gap-0.5">
      <figcaption className="text-xs font-semibold text-text-muted">{title}</figcaption>
      <svg
        role="img"
        aria-label={description}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        data-baseline={BASELINE_Y}
        className="w-full font-mono text-text"
      >
        {segments.map((segment, i) =>
          (["max", "min"] as const).map((key) => (
            <polygon
              key={`${i}-${key}`}
              data-series={key}
              points={area(segment, key)}
              className="fill-accent/15 stroke-accent"
              strokeWidth={1}
              strokeLinejoin="round"
            />
          )),
        )}
        <line
          x1={px(xStart)}
          x2={px(last.x_m)}
          y1={BASELINE_Y}
          y2={BASELINE_Y}
          className="stroke-text"
          strokeWidth={1.5}
        />
        {supports.map((x) => (
          <path
            key={`support-${x}`}
            data-support={x}
            d={`M ${px(x)} ${BASELINE_Y} l -3 5 h 6 z`}
            className="fill-text-muted"
          />
        ))}
        {labels.map((label) => {
          const x = px(label.x_m);
          const below = py(label.value) >= BASELINE_Y;
          const [value, at] = splitLabel(label.text);
          const y = below
            ? Math.min(py(label.value) + LABEL_GAP + LINE_HEIGHT, HEIGHT - LINE_HEIGHT - 1)
            : Math.max(py(label.value) - LABEL_GAP - LINE_HEIGHT, LINE_HEIGHT);
          const anchor = x < EDGE_ZONE ? "start" : x > WIDTH - EDGE_ZONE ? "end" : "middle";
          return (
            <text
              key={`${label.text}-${label.x_m}`}
              data-label={label.text}
              x={x}
              y={y}
              textAnchor={anchor}
              fontSize={8}
              className="fill-text"
            >
              <tspan x={x}>{value}</tspan>
              {at && (
                <tspan x={x} dy={LINE_HEIGHT} className="fill-text-muted">
                  {at}
                </tspan>
              )}
            </text>
          );
        })}
      </svg>
    </figure>
  );
}

/** "168.5 kN·m @ 2.57 m" → ["168.5 kN·m", "@ 2.57 m"] (two short lines). */
function splitLabel(text: string): [string, string] {
  const at = text.indexOf(" @ ");
  return at < 0 ? [text, ""] : [text.slice(0, at), text.slice(at + 1)];
}
