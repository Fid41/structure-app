import { describe, expect, it } from "vitest";

import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { targetsFor } from "./loadTargets";

// Only the fields targetsFor reads; the engine view carries many more.
const view = {
  slabs: [
    { id: "S1", is_cantilever: false },
    { id: "S2", is_cantilever: true },
  ],
  beams: [{ id: "B1" }],
  columns: [],
  storeys: [],
} as unknown as ModelView;

describe("targetsFor line loads", () => {
  it("takes beams and cantilever slabs (free edge), not other slabs", () => {
    expect(targetsFor(view, ["B1", "S1", "S2"], "line")?.ids).toEqual(["B1", "S2"]);
    expect(targetsFor(view, ["S1"], "line")).toBeNull();
    expect(targetsFor(view, ["S2"], "area")?.ids).toEqual(["S2"]);
  });
});
