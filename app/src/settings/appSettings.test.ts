import { describe, expect, it } from "vitest";
import {
  APP_DEFAULTS,
  appSettingsFrom,
  createAppSettingsStore,
  createSerial,
  readAppSettings,
} from "./appSettings";
import { createRecentStore } from "./recent";

const FILE = "C:/userData/app-settings.json";

/** An in-memory file system shared by the stores, as the main process wires them. */
function memoryFs(initial: Record<string, string> = {}) {
  const files = new Map(Object.entries(initial));
  return {
    files,
    readFile: (p: string) => {
      const text = files.get(p);
      return text === undefined
        ? Promise.reject(Object.assign(new Error("ENOENT"), { code: "ENOENT" }))
        : Promise.resolve(text);
    },
    writeFile: (p: string, data: string) => {
      files.set(p, data);
      return Promise.resolve();
    },
    rename: (from: string, to: string) => {
      const text = files.get(from);
      if (text !== undefined) files.set(to, text);
      files.delete(from);
      return Promise.resolve();
    },
  };
}

function stores(fs: ReturnType<typeof memoryFs>) {
  const serial = createSerial();
  const app = createAppSettingsStore(
    { ...fs, settingsPath: FILE, serial },
    appSettingsFrom(fs.files.get(FILE) ?? null),
  );
  const recent = createRecentStore({
    ...fs,
    exists: () => Promise.resolve(true),
    settingsPath: FILE,
    now: () => new Date("2026-11-21T09:00:00Z"),
    caseInsensitive: true,
    serial,
  });
  return { app, recent };
}

describe("app settings", () => {
  it("first run: the defaults (light, mm, BS 8110, engine edition, Start screen)", () => {
    expect(appSettingsFrom(null)).toEqual({
      theme: "light",
      default_length_unit: "mm",
      default_code: "BS8110",
      default_edition: {},
      show_start_screen: true,
    });
    expect(appSettingsFrom("not json")).toEqual(APP_DEFAULTS);
    expect(appSettingsFrom('{"app": 5}')).toEqual(APP_DEFAULTS);
  });

  it("keeps only valid fields", () => {
    expect(
      readAppSettings({
        theme: "system",
        default_length_unit: "km",
        default_code: "ACI",
        default_edition: { EC2: "UK NA", ACI: "x", BS8110: 5 },
        show_start_screen: "no",
        extra: 1,
      }),
    ).toEqual({ theme: "system", default_edition: { EC2: "UK NA" } });
    expect(readAppSettings(null)).toEqual({});
    expect(readAppSettings([1])).toEqual({});
  });

  it("saves a change and reads it back after a restart", async () => {
    const fs = memoryFs();
    const first = stores(fs);
    const saved = await first.app.update({ theme: "dark", default_length_unit: "m" });
    expect(saved).toEqual({ ...APP_DEFAULTS, theme: "dark", default_length_unit: "m" });
    expect(first.app.current()).toEqual(saved);
    // Restart: a new main process reads the file at start-up.
    const second = stores(fs);
    expect(second.app.current()).toEqual(saved);
    await second.app.update({
      default_code: "EC2",
      default_edition: { EC2: "Recommended (CEN)" },
      show_start_screen: false,
    });
    expect(stores(fs).app.current()).toEqual({
      theme: "dark",
      default_length_unit: "m",
      default_code: "EC2",
      default_edition: { EC2: "Recommended (CEN)" },
      show_start_screen: false,
    });
  });

  it("an invalid change is ignored, the rest is saved", async () => {
    const fs = memoryFs();
    const { app } = stores(fs);
    expect(await app.update({ theme: "blue", show_start_screen: false })).toEqual({
      ...APP_DEFAULTS,
      show_start_screen: false,
    });
  });

  it("shares the file with the recent list: neither overwrites the other", async () => {
    const fs = memoryFs({ [FILE]: JSON.stringify({ other: "kept" }) });
    const { app, recent } = stores(fs);
    // Started together: the shared queue runs them one after the other.
    await Promise.all([
      recent.add("C:/jobs/a.mtsd", "A"),
      app.update({ theme: "system" }),
      recent.add("C:/jobs/b.mtsd", "B"),
    ]);
    const file = JSON.parse(fs.files.get(FILE) ?? "{}") as Record<string, unknown>;
    expect(file["other"]).toBe("kept");
    expect((file["app"] as { theme: string }).theme).toBe("system");
    expect((file["recent"] as { name: string }[]).map((r) => r.name)).toEqual(["B", "A"]);
    expect([...fs.files.keys()]).toEqual([FILE]); // written by a temp file + rename
  });
});
