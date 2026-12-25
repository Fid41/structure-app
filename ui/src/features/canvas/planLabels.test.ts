// Plan labels by zoom (plan-label cleanup, founder 2026-12-24), on the recorded sample plan
// (plan-views.json): names only zoomed out, full labels and column sizes zoomed in, nothing
// drawn on top of anything, the founder's priority order, labels crossing other members
// hidden, the selection always in full, the hover text of what is shortened or hidden.
import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { labelBoxes, type IssueMarks } from "./ElementLayer";
import { centredBox, overlaps } from "./labelSpace";
import { storeyPlans, type ColumnPlan, type StoreyPlans } from "./placement";
import { COLUMN_SIZE_MIN_px, placeLabels, type PlacedLabel } from "./planLabels";
import type { ViewTransform, WorldPoint } from "./transform";

const SAMPLE = plan.sample as ModelView;
// every element undesigned (no status glyph), unless a test gives it a status
const undesigned = <T extends { status: string }>(list: readonly T[]) =>
  list.map((e) => ({ ...e, status: "not_designed" as const }));
const recorded = storeyPlans(SAMPLE, "L1");
const L1: StoreyPlans = {
  ...recorded,
  columns: undesigned(recorded.columns),
  beams: undesigned(recorded.beams),
  walls: undesigned(recorded.walls),
  slabs: undesigned(recorded.slabs),
  foundations: undesigned(recorded.foundations),
};
const NONE = new Set<string>();
const NO_MARKS: IssueMarks = new Map();
const at = (scale: number): ViewTransform => ({ scale, tx: 100, ty: 600 });
const texts = (labels: readonly PlacedLabel[], name = "element-label") =>
  labels.filter((l) => l.name === name).map((l) => l.text);
const boxOf = (l: PlacedLabel) => centredBox(l.x, l.y, l.text.length * 11 * 0.55, 11, l.rotation);

const shifted = (p: WorldPoint, dx: number, dy: number) => ({
  x_mm: p.x_mm + dx,
  y_mm: p.y_mm + dy,
});
function columnBeside(
  c: ColumnPlan,
  id: string,
  dx: number,
  status = c.status,
  dy = 0,
): ColumnPlan {
  return {
    ...c,
    id,
    label_text: id,
    status,
    centre: shifted(c.centre, dx, dy),
    outline: c.outline.map((p) => shifted(p, dx, dy)),
  };
}

describe("plan labels by zoom", () => {
  it("zoomed out: names only, no column sizes; the full text kept for hover", () => {
    const { labels, short } = placeLabels(L1, at(0.01), true, NONE, NO_MARKS);
    expect(texts(labels).every((t) => !t.includes("×"))).toBe(true);
    expect(texts(labels, "element-size")).toEqual([]);
    expect(texts(labels)).toContain("B1"); // 6 m = 60 px: no room for "B1 230×450"
    expect(short.get("B1")).toBe("B1 300×600");
    expect(short.get("C1")).toBe("C1 300×300"); // the column's name and size
  });

  it("zoomed in: full labels, and column sizes from 40 px wide", () => {
    const scale = COLUMN_SIZE_MIN_px / 300; // C1 is 300 mm: exactly 40 px
    // C1 moved clear of the frame (in place, its name and size cross wall W1)
    const free = {
      ...L1,
      columns: [columnBeside(L1.columns[0] as ColumnPlan, "C1", 3000, "not_designed", -3000)],
    };
    const { labels, short } = placeLabels(free, at(scale), true, NONE, NO_MARKS);
    expect(texts(labels)).toContain("B1 300×600");
    expect(texts(labels, "element-size")).toContain("300×300");
    expect(short.has("B1")).toBe(false);
    const under = placeLabels(free, at(scale * 0.99), true, NONE, NO_MARKS);
    expect(texts(under.labels, "element-size")).toEqual([]);
  });

  it("a column between beams on its grid lines takes a corner; its size sits beyond its name", () => {
    const c1 = L1.columns[0] as ColumnPlan;
    const b1 = L1.beams[0];
    if (b1 === undefined) throw new Error("no B1");
    const { x_mm: x, y_mm: y } = c1.centre;
    const beam = (id: string, from: WorldPoint, to: WorldPoint, band: WorldPoint[]) => ({
      ...b1,
      id,
      label_text: id,
      start: from,
      end: to,
      label_point: from,
      outline: band,
    });
    const p = (dx: number, dy: number) => ({ x_mm: x + dx, y_mm: y + dy });
    // a frame: beams along both grid lines through the column, above, below and beside it
    const frame: StoreyPlans = {
      ...L1,
      columns: [c1],
      walls: [],
      slabs: [],
      foundations: [],
      beams: [
        beam("B8", p(0, -4000), p(0, 4000), [
          p(-115, -4000),
          p(115, -4000),
          p(115, 4000),
          p(-115, 4000),
        ]),
        beam("B9", p(-4000, 0), p(4000, 0), [
          p(-4000, -115),
          p(4000, -115),
          p(4000, 115),
          p(-4000, 115),
        ]),
      ],
    };
    const t = at(0.15); // C1 300 mm = 45 px: its size shows
    // a ⚠ widens the label's box on both sides: its corner place allows for that
    const badged: IssueMarks = new Map([["C1", "warning"]]);
    for (const marks of [NO_MARKS, badged]) {
      const { labels } = placeLabels(frame, t, true, NONE, marks);
      const box = labelBoxes(
        labels.filter((l) => l.plan.id === "C1" && l.name === "element-label"),
        marks,
      )[0];
      expect(box, "C1's name is shown").toBeDefined();
    }
    const { labels } = placeLabels(frame, t, true, NONE, NO_MARKS);
    const name = labels.find((l) => l.name === "element-label" && l.text === "C1");
    const size = labels.find((l) => l.name === "element-size" && l.text === "300×300");
    if (name === undefined || size === undefined) throw new Error("C1 name or size hidden");
    const centre = { x: t.tx + x * t.scale, y: t.ty - y * t.scale };
    expect(Math.abs(name.x - centre.x)).toBeGreaterThan(22.5); // beside the column, not above it
    // lined up with the name's edge nearest the column
    const w = (l: PlacedLabel) => l.text.length * 11 * 0.55;
    const inner = (l: PlacedLabel) => (name.x > centre.x ? l.x - w(l) / 2 : l.x + w(l) / 2);
    expect(inner(size)).toBeCloseTo(inner(name), 6);
    // the size goes on the side of the name away from the column
    expect(Math.abs(size.y - centre.y)).toBeGreaterThan(Math.abs(name.y - centre.y));
  });

  it("never draws a label on top of another, at any zoom", () => {
    const busy: StoreyPlans = {
      ...L1,
      columns: [0, 1, 2, 3, 4].map((i) =>
        columnBeside(L1.columns[0] as ColumnPlan, `C${String(10 + i)}`, i * 350),
      ),
    };
    for (const scale of [0.005, 0.02, 0.05, 0.15]) {
      const { labels } = placeLabels(busy, at(scale), true, NONE, NO_MARKS);
      const boxes = labels.map(boxOf);
      for (let i = 0; i < boxes.length; i++)
        for (let j = i + 1; j < boxes.length; j++)
          expect(
            overlaps(boxes[i] as never, boxes[j] as never),
            `${String(scale)} ${String(i)} ${String(j)}`,
          ).toBe(false);
    }
  });

  it("counts the model-check badge before a name: badged labels never touch either", () => {
    const busy: StoreyPlans = {
      ...L1,
      columns: [0, 1, 2, 3].map((i) =>
        columnBeside(
          L1.columns[0] as ColumnPlan,
          `C${String(10 + i)}`,
          i * 900,
          "not_designed",
          -3000,
        ),
      ),
    };
    const marks: IssueMarks = new Map(busy.columns.map((c) => [c.id, "warning"] as const));
    for (const scale of [0.02, 0.04, 0.08]) {
      const { labels } = placeLabels(busy, at(scale), true, NONE, marks);
      const boxes = labelBoxes(labels, marks); // with the ⚠ before each name
      for (let i = 0; i < boxes.length; i++)
        for (let j = i + 1; j < boxes.length; j++)
          expect(overlaps(boxes[i] as never, boxes[j] as never)).toBe(false);
    }
  });

  it("priority: selected → design fail → errors → warnings → columns, beams, slabs, footings", () => {
    // a pair of columns clear of every member (3 m right, 3 m below the frame)
    const away = (c: ColumnPlan) => columnBeside(c, c.id, 3000, c.status, -3000);
    const c1 = away(L1.columns[0] as ColumnPlan);
    // five more columns on the same spot take the other five places a name can go
    const crowd = ["C2", "C3", "C4", "C5", "C6"].map((id) =>
      away(columnBeside(L1.columns[0] as ColumnPlan, id, 0)),
    );
    const pair = (second: ColumnPlan): StoreyPlans => ({
      ...L1,
      columns: [c1, ...crowd, away(second)],
    });
    const scale = 0.02; // C9 on the same spot as well: every place of its name is taken
    const plain = placeLabels(
      pair(columnBeside(L1.columns[0] as ColumnPlan, "C9", 0)),
      at(scale),
      true,
      NONE,
      NO_MARKS,
    );
    expect(texts(plain.labels)).toContain("C1");
    expect(texts(plain.labels)).not.toContain("C9");
    expect(plain.short.has("C9")).toBe(true);
    const failing = placeLabels(
      pair(columnBeside(L1.columns[0] as ColumnPlan, "C9", 0, "fail")),
      at(scale),
      true,
      NONE,
      NO_MARKS,
    );
    expect(texts(failing.labels).some((t) => t.startsWith("C9"))).toBe(true);
    expect(texts(failing.labels)).not.toContain("C6"); // the last plain column gives way
    const warned = placeLabels(
      pair(columnBeside(L1.columns[0] as ColumnPlan, "C9", 0)),
      at(scale),
      true,
      NONE,
      new Map([["C9", "warning"]]),
    );
    expect(texts(warned.labels)).toContain("C9");
    const error = new Map([
      ["C1", "error"],
      ["C9", "warning"],
    ] as const);
    expect(
      texts(
        placeLabels(
          pair(columnBeside(L1.columns[0] as ColumnPlan, "C9", 0)),
          at(scale),
          true,
          NONE,
          error,
        ).labels,
      ),
    ).toContain("C1");
    const chosen = placeLabels(
      pair(columnBeside(L1.columns[0] as ColumnPlan, "C9", 0, "fail")),
      at(scale),
      true,
      new Set(["C1"]),
      NO_MARKS,
    );
    expect(texts(chosen.labels)).toContain("C1"); // selected beats a design fail
  });

  it("a label crossing another member is hidden; selected, it shows in full anyway", () => {
    const b1 = L1.beams[0];
    if (b1 === undefined) throw new Error("no B1");
    const near = {
      ...b1,
      id: "B9",
      label_text: "B9",
      start: shifted(b1.start, 0, 400),
      end: shifted(b1.end, 0, 400),
      label_point: shifted(b1.label_point, 0, 400),
      outline: b1.outline.map((p) => shifted(p, 0, 400)),
    };
    const plans: StoreyPlans = { ...L1, beams: [b1, near] };
    const { labels, short } = placeLabels(plans, at(0.03), true, NONE, NO_MARKS);
    // B1's label sits on its upper side, across B9 (400 mm = 12 px above): hidden
    expect(texts(labels).some((t) => t.startsWith("B1"))).toBe(false);
    expect(short.get("B1")).toBe("B1 300×600");
    const chosen = placeLabels(plans, at(0.03), true, new Set(["B1"]), NO_MARKS);
    expect(texts(chosen.labels)).toContain("B1 300×600");
  });

  it("Show sizes off: no sizes in labels or on hover", () => {
    const { labels, short } = placeLabels(L1, at(0.2), false, NONE, NO_MARKS);
    expect(texts(labels).some((t) => t.includes("×"))).toBe(false);
    expect(texts(labels, "element-size")).toEqual([]);
    expect([...short.values()].some((t) => t.includes("×"))).toBe(false);
  });
});
