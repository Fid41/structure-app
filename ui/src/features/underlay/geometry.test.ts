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
  it("builds one path per layer from the engine's polylines, closing closed ones", () => {
    const { paths } = prepareGeometry(GEOMETRY, fakePath);
    const expected = new Map<number, string[]>();
    for (const line of GEOMETRY.polylines) {
      const [layer = 0, closed = 0, ...xy] = line;
      const calls = expected.get(layer) ?? [];
      for (let i = 0; i + 1 < xy.length; i += 2)
        calls.push(`${i === 0 ? "M" : "L"}${xy[i]},${xy[i + 1]}`);
      if (closed === 1) calls.push("Z");
      expected.set(layer, calls);
    }
    expect([...paths.keys()].sort()).toEqual([...expected.keys()].sort());
    for (const [layer, calls] of expected) expect(callsOf(paths.get(layer))).toEqual(calls);
    // The outline is closed: its path ends with Z.
    expect(callsOf(paths.get(2))?.at(-1)).toBe("Z");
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
    expect(prepared.paths.size).toBe(0);
    expect(nearestVertex(prepared.index, { x: 0, y: 0 }, 100)).toBeNull();
  });
});

describe("nearestVertex", () => {
  const { index } = prepareGeometry(GEOMETRY, fakePath);

  it("returns the nearest vertex within the radius, as stored", () => {
    expect(nearestVertex(index, { x: 10300, y: 200 }, 1000)).toEqual({ x: 10000, y: 0 });
    expect(nearestVertex(index, { x: 119500, y: 89000 }, 2000)).toEqual({ x: 120000, y: 90000 });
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
    });
  });
});
