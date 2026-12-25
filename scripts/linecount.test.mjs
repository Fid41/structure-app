// The production line count (founder, 2026-12-25).
import assert from "node:assert/strict";
import { test } from "node:test";
import { LIMIT, isProduction, lineCount, parseNumstat, report, summarise } from "./linecount.mjs";

test("production files are code under the source roots, not tests, fixtures or generated code", () => {
  for (const path of [
    "engine/src/engine/reports/notes/book.py",
    "ui/src/features/canvas/planLabels.ts",
    "ui/src/features/canvas/LabelHover.tsx",
    "ui/src/index.css",
    "app/src/main.ts",
    "scripts/linecount.mjs",
  ])
    assert.ok(isProduction(path), path);
  for (const path of [
    "engine/tests/reports/test_notes.py",
    "ui/src/features/canvas/planLabels.test.ts",
    "ui/src/features/canvas/planLabels.perf.test.ts",
    "ui/src/test/konvaMock.tsx",
    "ui/src/api/generated/schema.ts",
    "ui/src/api/generated/fixtures/plan-views.json",
    "engine/tests/fixtures/building_4storey.py",
    "scripts/linecount.test.mjs",
    "docs/progress-tracker.md",
    "engine/src/engine/reports/fonts/OFL.txt",
    "package.json",
  ])
    assert.ok(!isProduction(path), path);
});

test("numstat rows are summed over production files; binary rows skipped", () => {
  const rows = parseNumstat(
    [
      "10\t2\tengine/src/engine/a.py",
      "5\t0\tui/src/b.ts",
      "40\t1\tengine/tests/test_a.py",
      "-\t-\tengine/src/engine/reports/fonts/x.ttf",
    ].join("\n"),
  );
  assert.equal(rows.length, 3);
  const result = summarise(rows);
  assert.deepEqual([result.added, result.removed, result.net, result.over], [15, 2, 13, false]);
  assert.deepEqual(
    result.files.map((r) => r.path),
    ["engine/src/engine/a.py", "ui/src/b.ts"],
  );
});

test("line count of a new file", () => {
  assert.equal(lineCount(""), 0);
  assert.equal(lineCount("a\nb\n"), 2);
  assert.equal(lineCount("a\nb"), 2);
});

test("a loud warning only above the limit", () => {
  const at = summarise([{ path: "ui/src/a.ts", added: LIMIT, removed: 0 }]);
  assert.ok(!report(at).some((line) => line.includes("OVER")));
  const over = summarise([{ path: "ui/src/a.ts", added: LIMIT + 1, removed: 0 }]);
  assert.match(report(over).at(-1), /^!!! OVER 700: 701 production lines added/);
});
