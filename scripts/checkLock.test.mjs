// The full check's machine-wide lock (founder, 2026-12-23).
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { acquire, running } from "./checkLock.mjs";

const fresh = () => join(mkdtempSync(join(tmpdir(), "check-lock-")), "check.lock");

test("a second check waits, says so once, and runs when the first releases", async () => {
  const path = fresh();
  const first = await acquire({ path, me: { pid: process.pid, cwd: "a" } });
  assert.equal(JSON.parse(readFileSync(path, "utf8")).cwd, "a");
  const said = [];
  let polls = 0;
  const second = acquire({
    path,
    me: { pid: process.pid + 1, cwd: "b" },
    alive: () => true,
    say: (line) => said.push(line),
    sleep: async () => {
      polls += 1;
      if (polls === 3) first();
    },
  });
  const release = await second;
  assert.equal(said.length, 1);
  assert.match(said[0], /Another check is running \(PID \d+, a, since .+\); waiting/);
  assert.equal(JSON.parse(readFileSync(path, "utf8")).cwd, "b");
  release();
  release(); // twice is safe
  assert.equal(existsSync(path), false);
});

test("a lock left by a check that is gone is taken over", async () => {
  const path = fresh();
  writeFileSync(path, JSON.stringify({ pid: 999999, cwd: "old", started: "then" }));
  const release = await acquire({
    path,
    alive: () => false,
    sleep: async () => assert.fail("waited"),
  });
  assert.equal(JSON.parse(readFileSync(path, "utf8")).pid, process.pid);
  release();
});

test("release leaves another owner's lock alone", async () => {
  const path = fresh();
  const release = await acquire({ path });
  writeFileSync(path, JSON.stringify({ pid: 4242, cwd: "other", started: "now" }));
  release();
  assert.equal(JSON.parse(readFileSync(path, "utf8")).pid, 4242);
});

test("running: this process yes, an impossible pid no", () => {
  assert.equal(running(process.pid), true);
  assert.equal(running(0), false);
  assert.equal(running(2 ** 31 - 2), false);
});
