// A machine-wide lock for the full check (founder, 2026-12-23): two `npm run check` runs from
// different worktrees never run at once; the second waits and says so. The lock is a file in the
// OS temp folder created exclusively ("wx") holding the owner's pid, start time and folder; a
// lock whose pid is no longer running is stale and taken over.
import { openSync, readFileSync, rmSync, writeSync, closeSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const LOCK_PATH = join(tmpdir(), "structureApp-check.lock");
export const POLL_MS = 5000;

const realFs = { openSync, readFileSync, rmSync, writeSync, closeSync };

/** Is a process with this pid running? (EPERM: running under another user.) */
export function running(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code === "EPERM";
  }
}

function read(fs, path) {
  try {
    return JSON.parse(fs.readFileSync(path, "utf8"));
  } catch {
    return null; // gone, or being written: try again
  }
}

/** Take the lock, waiting while another live check holds it. Returns release(). */
export async function acquire({
  path = LOCK_PATH,
  fs = realFs,
  alive = running,
  sleep = (ms) => new Promise((r) => setTimeout(r, ms)),
  say = console.log,
  me = { pid: process.pid, cwd: process.cwd() },
  pollMs = POLL_MS,
} = {}) {
  let told = false;
  for (;;) {
    try {
      const fd = fs.openSync(path, "wx");
      fs.writeSync(fd, JSON.stringify({ ...me, started: new Date().toISOString() }));
      fs.closeSync(fd);
      let released = false;
      return () => {
        if (released) return;
        released = true;
        const held = read(fs, path);
        if (held?.pid === me.pid) fs.rmSync(path, { force: true });
      };
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
    }
    const held = read(fs, path);
    if (held !== null && !alive(held.pid)) {
      fs.rmSync(path, { force: true }); // stale: its check is gone
      continue;
    }
    if (!told && held !== null) {
      say(
        `Another check is running (PID ${held.pid}, ${held.cwd}, since ${held.started}); waiting…`,
      );
      told = true;
    }
    await sleep(pollMs);
  }
}
