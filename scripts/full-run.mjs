// The full check before a commit: lint, typecheck and every test suite (`npm run test`:
// UI, app, scripts, engine parallel pass, engine timing pass). Runs all three steps even
// after a failure, so every problem shows, saves the whole output to a log, prints each
// step's result and the suites' summary lines, and exits non-zero when any step failed:
// its exit code can be trusted (founder, 2026-12-20). Keeps the PC awake for the whole run
// (keepAwake.mjs), released at the end, on failure and on Ctrl+C. Holds a machine-wide lock
// (checkLock.mjs) so checks from different worktrees never run at once: a second one waits.
// Ends with the production line count against HEAD (linecount.mjs), loud above 700.
//
// Usage: node scripts/full-run.mjs [LOG_FILE]   (default: full-run.log in the OS temp folder)
import { spawn } from "node:child_process";
import { createWriteStream, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { acquire } from "./checkLock.mjs";
import { keepAwake } from "./keepAwake.mjs";
import { count, report } from "./linecount.mjs";

const STEPS = ["lint", "typecheck", "test"];
// vitest "Tests  679 passed (679)", node --test "# pass 80" / "# fail 0", pytest "== 3676 passed …"
const SUMMARY = /^\s*(Tests\s+\d|# (pass|fail) \d)|^=+ .*\b(passed|failed|error)/;

function run(command, args, log) {
  return new Promise((resolve) => {
    const child = spawn(command, args, { shell: true, stdio: ["ignore", "pipe", "pipe"] });
    for (const stream of [child.stdout, child.stderr]) {
      stream.on("data", (chunk) => {
        process.stdout.write(chunk);
        log.write(chunk);
      });
    }
    child.on("close", (code) => resolve(code ?? 1));
  });
}

function summaryLines(text) {
  return text.split(/\r?\n/).filter((line) => SUMMARY.test(line));
}

async function main() {
  const unlock = await acquire();
  const awake = keepAwake();
  process.once("exit", () => {
    awake.release();
    unlock();
  });
  process.once("SIGINT", () => {
    awake.release();
    unlock();
    process.exit(130);
  });
  console.log((await awake.ready) ? "keeping the PC awake during the run" : "");
  const path = process.argv[2] ?? join(tmpdir(), "full-run.log");
  const log = createWriteStream(path);
  const results = [];
  for (const step of STEPS) {
    log.write(`\n===== npm run ${step} =====\n`);
    results.push([step, await run("npm", ["run", step], log)]);
  }
  await new Promise((resolve) => log.end(resolve));
  const failed = results.filter(([, code]) => code !== 0);
  console.log("\n===== full run =====");
  for (const line of summaryLines(readFileSync(path, "utf8"))) console.log(line.trim());
  for (const [step, code] of results)
    console.log(`${code === 0 ? "ok  " : "FAIL"} npm run ${step} (exit ${code})`);
  console.log("\n===== production lines against HEAD (npm run linecount) =====");
  for (const line of report(count())) console.log(line);
  console.log(failed.length ? `FAILED: ${failed.map(([s]) => s).join(", ")}` : "ALL GREEN");
  console.log(`log: ${path}`);
  awake.release();
  unlock();
  process.exit(failed.length ? 1 : 0);
}

await main();
