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

test("the production build contains neither dev page nor its route, and ships the fonts", async () => {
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
    // Fonts (spec 28): the app UI in IBM Plex Sans and Mono, Inter kept for the drawing sheet
    // (the engine's measuring font), JetBrains Mono gone from the UI; OFL licences shipped.
    const names = files(out).map((f) => path.basename(f));
    for (const font of [
      "ibm-plex-sans-latin-400",
      "ibm-plex-sans-latin-600",
      "ibm-plex-mono-latin-400",
      "inter-latin",
    ])
      assert.ok(
        names.some((n) => n.startsWith(font)),
        `no ${font} font file`,
      );
    assert.ok(!names.some((n) => /jetbrains/i.test(n)), "JetBrains Mono is still bundled");
    for (const licence of ["IBM-Plex-Sans-OFL.txt", "IBM-Plex-Mono-OFL.txt", "Inter-OFL.txt"])
      assert.ok(names.includes(licence), `licence ${licence} not shipped`);
  } finally {
    rmSync(out, { recursive: true, force: true });
  }
});
