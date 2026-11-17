// Request bodies rebuilt from the engine's view (no arithmetic: values copied and reordered).
import { describe, expect, it } from "vitest";
import { stateAfter } from "../../test/fakeGridsEngine";
import { moved, withLabel, withOrigin, withoutLine } from "./gridBodies";

const grid = (step: string) => {
  const g = stateAfter(step).view.grids[0];
  if (!g) throw new Error("no grid");
  return g;
};

describe("gridBodies", () => {
  it("moving the first line down keeps the start offset and hands over the bay", () => {
    // x-line (mm): X A 0, B 6000, …, F 30000, G 33000; Y 1 0, 2 4500, 3 9000, 4 13500.
    const body = moved(grid("x-line"), "x", 0, 1);
    expect(body.lines?.slice(0, 3)).toEqual([
      { label: "B", axis: "x", offset: 0 },
      { label: "A", axis: "x", spacing: 6000 },
      { label: "C", axis: "x", spacing: 6000 },
    ]);
  });

  it("moving the second line to the top swaps the labels at the start", () => {
    const body = moved(grid("x-line"), "x", 1, -1);
    expect(body.lines?.slice(0, 2)).toEqual([
      { label: "B", axis: "x", offset: 0 },
      { label: "A", axis: "x", spacing: 6000 },
    ]);
  });

  it("a move past either end changes nothing", () => {
    const g = grid("x-line");
    expect(moved(g, "x", 0, -1)).toEqual(withOrigin(g, {}));
    expect(moved(g, "y", 3, 1)).toEqual(withOrigin(g, {}));
  });

  it("other axis keeps its lines; x lines are sent before y lines", () => {
    const body = withLabel(grid("x-line"), "y", 1, "2A");
    expect(body.lines?.map((l) => l.label)).toEqual([..."ABCDEFG", "1", "2A", "3", "4"]);
  });

  it("deleting the first line keeps every other line where it is", () => {
    const body = withoutLine(grid("x-line"), "x", 0);
    expect(body.lines?.filter((l) => l.axis === "x")).toEqual(
      [6000, 12000, 18000, 24000, 30000, 33000].map((offset, i) => ({
        label: "BCDEFG"[i],
        axis: "x",
        offset,
      })),
    );
  });

  it("an origin edit keeps type, angle and lines", () => {
    const body = withOrigin(grid("x-line"), { origin_x: 12000 });
    expect(body).toMatchObject({ grid_type: "orthogonal", origin_x: 12000, origin_y: 0 });
    expect(body.angle_deg).toBe(0);
  });
});
