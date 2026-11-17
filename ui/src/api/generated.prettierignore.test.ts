// Prettier run from ui/ must leave the engine-generated files alone (they are written by
// `npm run api:generate` and the engine's UPDATE_UI_FIXTURES tests, not by hand).
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { getFileInfo } from "prettier";
import { describe, expect, it } from "vitest";

const UI_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const GENERATED = join(UI_ROOT, "src", "api", "generated");

function generatedFiles(): string[] {
  const fixtures = readdirSync(join(GENERATED, "fixtures")).map((f) => join("fixtures", f));
  return ["openapi.json", "schema.ts", ...fixtures].map((f) => join(GENERATED, f));
}

describe("prettier from ui/", () => {
  it("ignores every generated file (ui/.prettierignore)", async () => {
    const files = generatedFiles();
    expect(files.length).toBeGreaterThan(2);
    for (const file of files) {
      // The ignore file prettier finds when run from ui/.
      const info = await getFileInfo(file, { ignorePath: join(UI_ROOT, ".prettierignore") });
      expect(info.ignored, file).toBe(true);
    }
  });

  it("still formats ordinary source files", async () => {
    const file = join(UI_ROOT, "src", "api", "client.ts");
    const info = await getFileInfo(file, { ignorePath: join(UI_ROOT, ".prettierignore") });
    expect(info.ignored).toBe(false);
  });
});
