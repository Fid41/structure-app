// The production UI bundle (what Electron loads when packaged) holds no dev page: the dev
// routes sit behind import.meta.env.DEV, which Vite replaces with false, so the pages and
// their lazy imports are dropped (spec 09 step 4b, spec 11 step 3b).
// Run: node --test scripts/uiProductionBuild.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const UI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "ui");

function files(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? files(path.join(dir, entry.name)) : [path.join(dir, entry.name)],
  );
}

test("the production build contains neither dev page nor its route", async () => {
  const out = mkdtempSync(path.join(tmpdir(), "ui-prod-"));
  try {
    await build({
      root: UI,
      configFile: path.join(UI, "vite.config.ts"),
      logLevel: "silent",
      build: { outDir: out, emptyOutDir: true },
    });
    const text = files(out)
      .filter((f) => /\.(js|html|css)$/.test(f))
      .map((f) => readFileSync(f, "utf-8"))
      .join("\n");
    assert.ok(text.includes("Quick Design"), "the real app is in the bundle");
    for (const devOnly of [
      "#/dev/canvas-perf",
      "#/dev/view3d-perf",
      "3D performance",
      "Record frames",
      "fifteenStoreys",
      "#/dev/components",
      "Canvas performance",
      "Measure redraw",
      "dummyUnderlay",
      "CanvasPerfPage",
      "__selectionTrace",
    ])
      assert.ok(!text.includes(devOnly), `production bundle contains "${devOnly}"`);
  } finally {
    rmSync(out, { recursive: true, force: true });
  }
});
