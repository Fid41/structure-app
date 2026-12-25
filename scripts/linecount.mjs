// Production lines changed against a git revision (founder, 2026-12-25): the count behind the
// 700-line rule in CLAUDE.md. Lines added and removed per file, as `git diff --numstat`
// counts them, plus every line of new untracked files. Counts the files as they are on disk,
// so format each file before counting (prettier / ruff format), as the rule says.
//
// Production: engine/src, ui/src, app/src and scripts. Not counted: tests (*.test.*, test
// folders, tests/), docs, fixtures, snapshots, generated code (ui/src/api/generated) and any
// file that is not code.
//
// Usage: npm run linecount [-- REVISION]   (default HEAD: the uncommitted work)
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

export const LIMIT = 700;
const CODE = /\.(py|ts|tsx|mjs|js|css)$/;
const ROOTS = /^(engine\/src|ui\/src|app\/src|scripts)\//;
const NOT_PRODUCTION =
  /(\.test\.|\.perf\.test\.|(^|\/)(tests?|fixtures|snapshots|__pycache__)\/|^ui\/src\/api\/generated\/)/;

/** True for a production code file (repo-relative path, forward slashes). */
export function isProduction(path) {
  return ROOTS.test(path) && CODE.test(path) && !NOT_PRODUCTION.test(path);
}

/** Rows of `git diff --numstat` ("added\tremoved\tpath"); binary files ("-") are skipped. */
export function parseNumstat(text) {
  return text
    .split(/\r?\n/)
    .filter(Boolean)
    .map((line) => line.split("\t"))
    .filter(([added]) => added !== "-")
    .map(([added, removed, path]) => ({ path, added: Number(added), removed: Number(removed) }));
}

/** Production rows and their totals. */
export function summarise(rows) {
  const files = rows.filter((r) => isProduction(r.path));
  const added = files.reduce((sum, r) => sum + r.added, 0);
  const removed = files.reduce((sum, r) => sum + r.removed, 0);
  return { files, added, removed, net: added - removed, over: added > LIMIT };
}

/** Lines in a file's text, as git counts them (a final newline ends the last line). */
export function lineCount(text) {
  if (text === "") return 0;
  return text.split("\n").length - (text.endsWith("\n") ? 1 : 0);
}

function git(args) {
  return execFileSync("git", args, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
}

/** The count of the working tree against `revision` (tracked changes and new files). */
export function count(revision = "HEAD") {
  const tracked = parseNumstat(git(["diff", "--numstat", revision, "--", "."]));
  const untracked = git(["ls-files", "--others", "--exclude-standard"])
    .split(/\r?\n/)
    .filter((path) => path && isProduction(path))
    .map((path) => ({
      path,
      added: lineCount(readFileSync(path, "utf8")),
      removed: 0,
    }));
  return summarise([...tracked, ...untracked]);
}

/** The report lines; a loud warning above the limit. */
export function report(result) {
  const lines = result.files.map(
    (r) => `${String(r.added).padStart(5)} ${String(r.removed).padStart(5)}  ${r.path}`,
  );
  lines.push(
    `production lines: ${result.added} added, ${result.removed} removed, ${result.net} net`,
  );
  if (result.over)
    lines.push(
      `!!! OVER ${LIMIT}: ${result.added} production lines added. Stop and report (CLAUDE.md). !!!`,
    );
  return lines;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  for (const line of report(count(process.argv[2]))) console.log(line);
}
