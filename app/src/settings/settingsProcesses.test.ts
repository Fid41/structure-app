// Two app instances writing app-settings.json at the same moment (founder, 2026-11-29): one
// adds recent projects while the other changes the theme, in separate processes through the
// app's own stores. With the lock and the re-read under it, neither change is lost.
import { spawn } from "node:child_process";
import { mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fileLock, LOCK_STALE_MS } from "./settingsFile";

const WRITER = path.join(__dirname, "testing", "settingsWriter.mjs");
let folder = "";
let settingsPath = "";

beforeEach(async () => {
  folder = await mkdtemp(path.join(tmpdir(), "settings-processes-"));
  settingsPath = path.join(folder, "app-settings.json");
});

afterEach(async () => {
  await rm(folder, { recursive: true, force: true });
});

function run(role: "recent" | "theme", count: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [WRITER, settingsPath, role, String(count)], {
      stdio: ["ignore", "ignore", "pipe"],
    });
    let errors = "";
    child.stderr.on("data", (chunk: Buffer) => (errors += chunk.toString()));
    child.on("error", reject);
    child.on("exit", (code) =>
      code === 0
        ? resolve()
        : reject(new Error(`${role} writer exited ${String(code)}: ${errors}`)),
    );
  });
}

describe("two processes writing the settings file", () => {
  it("a recent add and a theme change at the same time: neither is lost", async () => {
    await writeFile(settingsPath, JSON.stringify({ other: "kept" }));
    await Promise.all([run("recent", 10), run("theme", 30)]);
    const file = JSON.parse(await readFile(settingsPath, "utf-8")) as Record<string, unknown>;
    const recent = (file["recent"] as { path: string }[]).map((e) => e.path);
    expect(recent).toEqual(
      Array.from({ length: 10 }, (_, i) => `C:/jobs/job${String(9 - i)}.mtsd`),
    );
    expect(file["app"]).toMatchObject({ theme: "dark" });
    expect(file["other"]).toBe("kept");
    // no lock or temp file left behind
    expect(await readdir(folder)).toEqual(["app-settings.json"]);
  }, 60_000);

  it("a lock left by a crashed instance is cleared once stale; a live one is waited for", async () => {
    const lockPath = `${settingsPath}.lock`;
    await writeFile(lockPath, "999999");
    const old = new Date(Date.now() - LOCK_STALE_MS - 1000);
    const { utimes } = await import("node:fs/promises");
    await utimes(lockPath, old, old);
    const release = await fileLock(settingsPath);
    let second = false;
    const waiting = fileLock(settingsPath).then((r) => {
      second = true;
      return r;
    });
    await new Promise((r) => setTimeout(r, 100));
    expect(second).toBe(false); // held: the other writer waits
    await release();
    await (
      await waiting
    )();
    expect(second).toBe(true);
    expect(await readdir(folder)).toEqual([]);
  });
});
