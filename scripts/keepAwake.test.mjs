// The full check's keep-awake helper (founder, 2026-12-23).
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { ES_CONTINUOUS, ES_SYSTEM_REQUIRED, holderScript, keepAwake } from "./keepAwake.mjs";

test("the holder sets ES_CONTINUOUS | ES_SYSTEM_REQUIRED, waits on stdin, then clears it", () => {
  const script = holderScript();
  assert.ok(
    script.includes(`SetThreadExecutionState(${(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) >>> 0})`),
  );
  assert.ok(
    script.indexOf("ReadToEnd") <
      script.lastIndexOf(`SetThreadExecutionState(${ES_CONTINUOUS >>> 0})`),
  );
});

test("release closes the holder's stdin once; other platforms start nothing", async () => {
  let ends = 0;
  const child = Object.assign(new EventEmitter(), {
    stdout: new EventEmitter(),
    stdin: { end: () => (ends += 1) },
  });
  const awake = keepAwake({ platform: "win32", start: () => child });
  child.stdout.emit("data", "awake\n");
  assert.equal(await awake.ready, true);
  awake.release();
  awake.release();
  assert.equal(ends, 1);
  let started = false;
  const other = keepAwake({ platform: "linux", start: () => (started = true) });
  assert.equal(await other.ready, false);
  assert.equal(started, false);
});

test(
  "on Windows the real holder starts and ends when released",
  { skip: process.platform !== "win32" },
  async () => {
    const awake = keepAwake();
    assert.equal(await awake.ready, true);
    awake.release();
  },
);
