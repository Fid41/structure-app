// Dev-only helpers for the canvas performance page (spec 09 step 4b): a load of dummy beams
// and frame statistics. Not model data, never in a production build.
import type { ElementSegment } from "../canvas/snapping";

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
