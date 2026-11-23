import { describe, expect, it } from "vitest";
import { recorded, UNDERLAY_STEPS } from "../../test/fakeGridsEngine";
import { nearestVertex, prepareGeometry, type Geometry } from "./geometry";

// The engine's preview geometry of the sample plan (engine/tests/api/underlay_samples.py),
// in stored units: a closed 120 000 × 90 000 outline on A-WALL, a line at x = 10 000 on
// A-DOOR, and one on the Hidden layer.
const GEOMETRY = recorded("inspect-geometry", UNDERLAY_STEPS).response as Geometry;

/** A Path2D stand-in that records its calls (jsdom has no Path2D). */
class FakePath {
  calls: string[] = [];
  moveTo(x: number, y: number) {
    this.calls.push(`M${x},${y}`);
  }
  lineTo(x: number, y: number) {
    this.calls.push(`L${x},${y}`);
  }
  closePath() {
    this.calls.push("Z");
  }
}
const fakePath = () => new FakePath() as unknown as Path2D;
const callsOf = (path: Path2D | undefined) => (path as unknown as FakePath | undefined)?.calls;

describe("prepareGeometry", () => {
  it("builds paths from the engine's polylines, closed ones ending at their start", () => {
    const { chunks } = prepareGeometry(GEOMETRY, fakePath);
    // one polyline per layer here, each in its own chunk with its bounds and size
    expect(chunks.map((c) => [c.layer, callsOf(c.path), c.box, c.max_size])).toEqual([
      [
        2,
        ["M0,0", "L120000,0", "L120000,90000", "L0,90000", "L0,0"], // no closePath (slow)
        { minX: 0, minY: 0, maxX: 120000, maxY: 90000 },
        120000,
      ],
      [1, ["M10000,0", "L10000,9000"], { minX: 10000, minY: 0, maxX: 10000, maxY: 9000 }, 9000],
      [
        4,
        ["M0,45000", "L120000,45000"],
        { minX: 0, minY: 45000, maxX: 120000, maxY: 45000 },
        120000,
      ],
    ]);
  });

  it("chunks by layer, by tile (16 per side) and by size class (powers of 4)", () => {
    const geometry: Geometry = {
      ...GEOMETRY,
      layers: ["A", "B"],
      polylines: [
        [0, 0, 0, 0, 160000, 0], // sets the bounds: tiles 10 000 wide
        [0, 0, 100, 100, 300, 100], // tile 0, size 200 (class 3)
        [0, 0, 500, 500, 700, 500], // same tile and class: same chunk
        [0, 0, 500, 500, 5000, 500], // size 4500 (class 6): another chunk
        [0, 0, 15000, 100, 15200, 100], // tile 1: another chunk
        [1, 0, 100, 100, 300, 100], // layer B: another chunk
      ],
      texts: [],
      centres: [],
    };
    const { chunks } = prepareGeometry(geometry, fakePath);
    expect(chunks.map((c) => [c.layer, callsOf(c.path)?.length, c.max_size])).toEqual([
      [0, 2, 160000],
      [0, 4, 200], // two polylines
      [0, 2, 4500],
      [0, 2, 200],
      [1, 2, 200],
    ]);
    expect(chunks[1]?.box).toEqual({ minX: 100, minY: 100, maxX: 700, maxY: 500 });
  });

  it("finds the bounds of every vertex", () => {
    expect(prepareGeometry(GEOMETRY, fakePath).index.bounds).toEqual({
      minX: 0,
      minY: 0,
      maxX: 120000,
      maxY: 90000,
    });
  });

  it("an empty drawing has no bounds", () => {
    const empty: Geometry = { ...GEOMETRY, polylines: [] };
    const prepared = prepareGeometry(empty, fakePath);
    expect(prepared.index.bounds).toBeNull();
    expect(prepared.chunks).toEqual([]);
    expect(nearestVertex(prepared.index, { x: 0, y: 0 }, 100)).toBeNull();
  });
});

describe("nearestVertex", () => {
  const { index } = prepareGeometry(GEOMETRY, fakePath);

  it("returns the nearest vertex within the radius, as stored, with its layer", () => {
    // layers: 0, A-DOOR (1), A-WALL (2), Defpoints, Hidden (4)
    expect(nearestVertex(index, { x: 10300, y: 200 }, 1000)).toEqual({ x: 10000, y: 0, layer: 1 });
    expect(nearestVertex(index, { x: 119500, y: 89000 }, 2000)).toEqual({
      x: 120000,
      y: 90000,
      layer: 2,
    });
  });

  it("skips vertices of layers that are not visible (step 3b)", () => {
    // (10 000, 0) is the door line's end; the wall outline corner (0, 0) is further away
    expect(nearestVertex(index, { x: 9000, y: 0 }, 10000, new Set([2]))).toEqual({
      x: 0,
      y: 0,
      layer: 2,
    });
    expect(nearestVertex(index, { x: 10300, y: 200 }, 1000, new Set([2]))).toBeNull();
    expect(nearestVertex(index, { x: 10300, y: 200 }, 1000, new Set([1]))).toEqual({
      x: 10000,
      y: 0,
      layer: 1,
    });
  });

  it("returns null when nothing is within the radius", () => {
    expect(nearestVertex(index, { x: 60000, y: 45000 }, 1000)).toBeNull();
    expect(nearestVertex(index, { x: 10300, y: 200 }, 100)).toBeNull();
  });

  it("looks across cell borders (the grid cell is 1/64 of the span)", () => {
    const cell = index.cell;
    expect(cell).toBe(120000 / 64);
    // A vertex just over the border of the cell the point is in.
    expect(nearestVertex(index, { x: 10000 - cell * 0.9, y: 0 }, cell)).toEqual({
      x: 10000,
      y: 0,
      layer: 1,
    });
  });
});
