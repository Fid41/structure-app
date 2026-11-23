// Dev-only helpers for the canvas performance page (spec 09 step 4b): a load of dummy beams
// and frame statistics. Not model data, never in a production build.
import type { ElementSegment } from "../canvas/snapping";
import type { Geometry } from "../underlay/geometry";

/** `count` horizontal dummy beams, `columns` per row, each `span_mm` long. */
export function dummyBeams(count: number, columns = 25, span_mm = 3000): ElementSegment[] {
  return Array.from({ length: count }, (_, i) => {
    const column = i % columns;
    const row = Math.floor(i / columns);
    return {
      id: `DB${i + 1}`,
      start: { x_mm: column * span_mm, y_mm: row * span_mm },
      end: { x_mm: (column + 1) * span_mm, y_mm: row * span_mm },
    };
  });
}

export interface FrameStats {
  frames: number;
  duration_ms: number;
  fps: number;
  /** 95th percentile time between frames. */
  p95_frame_ms: number;
  worst_frame_ms: number;
}

/** Frame statistics from requestAnimationFrame timestamps (ms, increasing). */
export function frameStats(timestamps: readonly number[]): FrameStats {
  const first = timestamps[0];
  const last = timestamps[timestamps.length - 1];
  if (first === undefined || last === undefined || timestamps.length < 2) {
    return {
      frames: timestamps.length,
      duration_ms: 0,
      fps: 0,
      p95_frame_ms: 0,
      worst_frame_ms: 0,
    };
  }
  const gaps = timestamps.slice(1).map((t, i) => t - (timestamps[i] ?? t));
  const sorted = [...gaps].sort((a, b) => a - b);
  const p95 = sorted[Math.min(sorted.length - 1, Math.ceil(0.95 * sorted.length) - 1)] ?? 0;
  const duration_ms = last - first;
  return {
    frames: gaps.length,
    duration_ms,
    fps: (gaps.length / duration_ms) * 1000,
    p95_frame_ms: p95,
    worst_frame_ms: sorted[sorted.length - 1] ?? 0,
  };
}

/** A dummy underlay of `count` entities in stored units (0.1 mm), shaped like the reader's
 * output over the dummy beams' 75 × 60 m area: walls (lines), rooms and 230 mm column
 * squares (closed), round columns (24 pieces), door swings (8-piece arcs) and room texts.
 * A seeded generator, so every run draws the same drawing. */
export function dummyUnderlay(count: number): Geometry {
  let seed = 7;
  const random = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const W = 750_000; // 75 m
  const H = 600_000; // 60 m
  const polylines: number[][] = [];
  const texts: (number | string)[][] = [];
  const centres: number[][] = [];
  for (let i = 0; i < count; i++) {
    const x = Math.round(random() * W);
    const y = Math.round(random() * H);
    const kind = i % 20;
    if (kind < 10) {
      const horizontal = random() < 0.5;
      const length = Math.round(5_000 + random() * 40_000);
      polylines.push([1, 0, x, y, horizontal ? x + length : x, horizontal ? y : y + length]);
    } else if (kind < 12) {
      const w = Math.round(20_000 + random() * 40_000);
      const h = Math.round(20_000 + random() * 40_000);
      polylines.push([1, 1, x, y, x + w, y, x + w, y + h, x, y + h]);
    } else if (kind < 14) {
      polylines.push([0, 1, x, y, x + 2300, y, x + 2300, y + 2300, x, y + 2300]);
      centres.push([0, x + 1150, y + 1150, x, y, x + 2300, y + 2300]);
    } else if (kind < 17) {
      const ring = [0, 1];
      for (let k = 0; k < 24; k++) {
        const a = (2 * Math.PI * k) / 24;
        ring.push(Math.round(x + 1500 * Math.cos(a)), Math.round(y + 1500 * Math.sin(a)));
      }
      polylines.push(ring);
      centres.push([0, x, y, x - 1500, y - 1500, x + 1500, y + 1500]);
    } else if (kind < 19) {
      const arc = [2, 0];
      for (let k = 0; k <= 8; k++) {
        const a = (Math.PI / 2) * (k / 8);
        arc.push(Math.round(x + 9000 * Math.cos(a)), Math.round(y + 9000 * Math.sin(a)));
      }
      polylines.push(arc);
    } else {
      texts.push([3, x, y, 2500, 0, `ROOM ${i}`]);
    }
  }
  return {
    format: 1,
    scale_mm: 0.1,
    layers: ["A-COLS", "A-WALL", "A-DOOR", "A-TEXT"],
    polylines,
    texts,
    centres,
  };
}
