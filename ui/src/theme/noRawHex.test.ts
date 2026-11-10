import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

// Spec 01 check: no raw hex colours outside the token file (src/index.css).
const SRC_DIR = join(import.meta.dirname, "..");
const SCANNED_DIRS = ["components", "features", "theme"];
const SOURCE_FILE = /\.(ts|tsx|css)$/;
const TEST_FILE = /\.test\.tsx?$/;
const RAW_HEX = /#[0-9a-fA-F]{3,8}\b/;

function listFiles(dir: string): string[] {
  let entries: string[];
  try {
    entries = readdirSync(dir);
  } catch {
    return [];
  }
  return entries.flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? listFiles(path) : [path];
  });
}

describe("design tokens", () => {
  it("no component or feature file contains a raw hex colour", () => {
    const offenders = SCANNED_DIRS.flatMap((d) => listFiles(join(SRC_DIR, d)))
      // Tests may hold reference hex values (e.g. contrast.test.ts); only app code is scanned.
      .filter((path) => SOURCE_FILE.test(path) && !TEST_FILE.test(path))
      .filter((path) => RAW_HEX.test(readFileSync(path, "utf8")))
      .map((path) => relative(SRC_DIR, path));

    expect(offenders).toEqual([]);
  });
});
