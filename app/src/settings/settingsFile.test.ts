// The settings file is shared by the recent list and the app settings, and can be written by
// another app instance at the same moment. A read that fails must never look like an empty
// file (it dropped the recent list once, founder 2026-11-21).
import { describe, expect, it, vi } from "vitest";
import { APP_DEFAULTS, appSettingsFrom, createAppSettingsStore, createSerial } from "./appSettings";
import { createRecentStore } from "./recent";
import { READ_ATTEMPTS, readSettingsFile } from "./settingsFile";

const FILE = "C:/userData/app-settings.json";
const BUILDING = "C:\\Users\\USER\\Desktop\\building.mtsd";
const WITH_RECENT = JSON.stringify({
  recent: [{ path: BUILDING, name: "building", opened_at: "2026-11-21T21:02:47.579Z" }],
});
const busy = () => Object.assign(new Error("EBUSY: resource busy or locked"), { code: "EBUSY" });
const missing = () => Object.assign(new Error("ENOENT"), { code: "ENOENT" });

/** A file system whose reads answer from a script first (busy, half-written…). */
function scriptedFs(text: string | null, script: (string | Error)[] = []) {
  const files = new Map<string, string>(text === null ? [] : [[FILE, text]]);
  const reads = [...script];
  const fs = {
    files,
    readFile: vi.fn((p: string) => {
      const next = reads.shift();
      if (next instanceof Error) return Promise.reject(next);
      if (next !== undefined) return Promise.resolve(next);
      const data = files.get(p);
      return data === undefined ? Promise.reject(missing()) : Promise.resolve(data);
    }),
    writeFile: vi.fn((p: string, data: string) => {
      files.set(p, data);
      return Promise.resolve();
    }),
    rename: vi.fn((from: string, to: string) => {
      const data = files.get(from);
      if (data !== undefined) files.set(to, data);
      files.delete(from);
      return Promise.resolve();
    }),
    settingsPath: FILE,
    sleep: () => Promise.resolve(),
    now: () => new Date("2026-11-21T22:00:00Z"),
  };
  return fs;
}

function stores(fs: ReturnType<typeof scriptedFs>) {
  const serial = createSerial();
  return {
    app: createAppSettingsStore({ ...fs, serial }, appSettingsFrom(fs.files.get(FILE) ?? null)),
    recent: createRecentStore({
      ...fs,
      exists: () => Promise.resolve(true),
      caseInsensitive: true,
      serial,
    }),
  };
}

const recentNames = (fs: ReturnType<typeof scriptedFs>) =>
  ((JSON.parse(fs.files.get(FILE) ?? "{}") as { recent?: { name: string }[] }).recent ?? []).map(
    (r) => r.name,
  );

describe("reading the settings file", () => {
  it("no file: empty, a new one is started", async () => {
    await expect(readSettingsFile(scriptedFs(null))).resolves.toEqual({});
  });

  it("busy for a moment (another instance writing): read again, nothing lost", async () => {
    const fs = scriptedFs(WITH_RECENT, [busy(), busy()]);
    const { recent } = stores(fs);
    expect((await recent.list()).map((r) => r.name)).toEqual(["building"]);
    expect(fs.readFile).toHaveBeenCalledTimes(3);
  });

  it("half-written when read (an in-place copy): read again, nothing lost", async () => {
    const fs = scriptedFs(WITH_RECENT, ['{"recent": [{"path": "C:\\\\Us']);
    expect((await stores(fs).recent.list()).map((r) => r.name)).toEqual(["building"]);
  });

  it("an app settings change never drops the recent list, even after a busy read", async () => {
    const fs = scriptedFs(WITH_RECENT, [busy()]);
    await stores(fs).app.update({ theme: "dark" });
    expect(recentNames(fs)).toEqual(["building"]);
    expect((JSON.parse(fs.files.get(FILE) ?? "{}") as { app: { theme: string } }).app.theme).toBe(
      "dark",
    );
  });

  it("still unreadable after the retries: an error, and nothing is written", async () => {
    const fs = scriptedFs(WITH_RECENT, Array.from({ length: READ_ATTEMPTS }, busy));
    await expect(stores(fs).app.update({ theme: "dark" })).rejects.toThrow(
      "The app settings file could not be read (EBUSY: resource busy or locked); nothing was changed",
    );
    expect(fs.writeFile).not.toHaveBeenCalled();
    expect(fs.files.get(FILE)).toBe(WITH_RECENT);
    // The recent list says so instead of showing an empty list.
    const again = scriptedFs(WITH_RECENT, Array.from({ length: READ_ATTEMPTS }, busy));
    await expect(stores(again).recent.list()).rejects.toThrow("could not be read");
  });

  it("corrupt for good: kept aside, then a new file; the recent add is not lost", async () => {
    const fs = scriptedFs("{ not json");
    await stores(fs).recent.add("C:\\jobs\\a.mtsd", "A");
    expect(fs.files.get(`${FILE}.corrupt-2026-11-21T22-00-00-000Z`)).toBe("{ not json");
    expect(recentNames(fs)).toEqual(["A"]);
  });

  it("the app settings change and the recent add keep each other", async () => {
    const fs = scriptedFs(WITH_RECENT);
    const { app, recent } = stores(fs);
    await Promise.all([
      app.update({ show_start_screen: false }),
      recent.add("C:\\jobs\\b.mtsd", "B"),
    ]);
    expect(recentNames(fs)).toEqual(["B", "building"]);
    expect(appSettingsFrom(fs.files.get(FILE) ?? null)).toEqual({
      ...APP_DEFAULTS,
      show_start_screen: false,
    });
  });
});
