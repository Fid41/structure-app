import { describe, expect, it } from "vitest";
import { dummyBeams, dummyUnderlay, frameStats } from "./canvasPerf";

describe("dummy beams", () => {
  it("lays out the requested count in rows of 3 m spans", () => {
    const beams = dummyBeams(500);
    expect(beams).toHaveLength(500);
    expect(new Set(beams.map((b) => b.id)).size).toBe(500);
    expect(beams[0]).toEqual({
      id: "DB1",
      start: { x_mm: 0, y_mm: 0 },
      end: { x_mm: 3000, y_mm: 0 },
    });
    expect(beams[26]).toEqual({
      id: "DB27",
      start: { x_mm: 3000, y_mm: 3000 },
      end: { x_mm: 6000, y_mm: 3000 },
    });
    expect(beams[499]?.end).toEqual({ x_mm: 75000, y_mm: 57000 });
  });
});

describe("frame statistics", () => {
  it("fps, 95th percentile and worst frame from rAF timestamps", () => {
    // 60 frames 16 ms apart, then one 50 ms frame.
    const stamps = Array.from({ length: 61 }, (_, i) => i * 16);
    stamps.push(960 + 50);
    const stats = frameStats(stamps);
    expect(stats.frames).toBe(61);
    expect(stats.duration_ms).toBe(1010);
    expect(stats.fps).toBeCloseTo((61 / 1010) * 1000, 9);
    expect(stats.p95_frame_ms).toBe(16);
    expect(stats.worst_frame_ms).toBe(50);
  });

  it("too few frames gives zeros", () => {
    expect(frameStats([]).fps).toBe(0);
    expect(frameStats([5]).frames).toBe(1);
  });
});

describe("dummyUnderlay", () => {
  it("makes the asked number of entities, the same every run, with centres for columns", () => {
    const a = dummyUnderlay(2000);
    expect(a.polylines.length + a.texts.length).toBe(2000);
    expect(a.texts).toHaveLength(100); // every 20th entity
    expect(a.centres).toHaveLength(500); // squares and round columns
    expect(dummyUnderlay(2000)).toEqual(a);
  });
});
