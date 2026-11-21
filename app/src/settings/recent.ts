// Recent projects (spec 08 step 3): the last 10 opened projects, kept in the app settings
// file `app-settings.json` in Electron's userData folder. Other keys in that file are kept.
// The file system is passed in so the rules can be tested without Electron.
import path from "node:path";
import { isProjectPath } from "../files/projectDialogs.js";
import { createSerial } from "./appSettings.js";

export const RECENT_LIMIT = 10;
export const NAME_MAX_LENGTH = 200; // engine project name limit (model/base.py Text)

export interface RecentDeps {
  readFile(filePath: string): Promise<string>;
  writeFile(filePath: string, data: string): Promise<void>;
  rename(from: string, to: string): Promise<void>;
  exists(filePath: string): Promise<boolean>;
  settingsPath: string;
  now(): Date;
  /** Windows paths are case-insensitive. */
  caseInsensitive: boolean;
  /** One operation at a time on the file, shared with the app settings (unit 3.5g-3). */
  serial?: <T>(action: () => Promise<T>) => Promise<T>;
}

export interface RecentEntry {
  path: string;
  name: string;
  opened_at: string; // ISO time
}

export interface RecentItem extends RecentEntry {
  missing: boolean; // the file is not there any more (moved, deleted, drive not connected)
}

type Settings = Record<string, unknown>;

function isEntry(value: unknown): value is RecentEntry {
  if (typeof value !== "object" || value === null) return false;
  const entry = value as Record<string, unknown>;
  return (
    isProjectPath(entry["path"]) &&
    typeof entry["name"] === "string" &&
    typeof entry["opened_at"] === "string"
  );
}

export function createRecentStore(deps: RecentDeps) {
  // One operation at a time, so two quick updates cannot overwrite each other.
  const serial = deps.serial ?? createSerial();

  const key = (p: string) => {
    const normal = path.normalize(p);
    return deps.caseInsensitive ? normal.toLowerCase() : normal;
  };

  async function readSettings(): Promise<Settings> {
    try {
      const parsed: unknown = JSON.parse(await deps.readFile(deps.settingsPath));
      return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)
        ? (parsed as Settings)
        : {};
    } catch {
      return {}; // missing, unreadable or corrupt: start again with an empty list
    }
  }

  function entries(settings: Settings): RecentEntry[] {
    const list = settings["recent"];
    return Array.isArray(list) ? list.filter(isEntry).slice(0, RECENT_LIMIT) : [];
  }

  async function write(settings: Settings, recent: RecentEntry[]): Promise<void> {
    const temp = `${deps.settingsPath}.tmp`;
    await deps.writeFile(temp, JSON.stringify({ ...settings, recent }, null, 2));
    await deps.rename(temp, deps.settingsPath);
  }

  async function withMissing(recent: RecentEntry[]): Promise<RecentItem[]> {
    return Promise.all(
      recent.map(async (entry) => ({ ...entry, missing: !(await deps.exists(entry.path)) })),
    );
  }

  return {
    list: () => serial(async () => withMissing(entries(await readSettings()))),

    /** Put a project at the top of the list (newest first, no duplicates, at most 10). */
    add: (filePath: unknown, name: unknown) =>
      serial(async () => {
        if (!isProjectPath(filePath)) throw new Error("Not a project file path");
        if (typeof name !== "string") throw new Error("Project name must be text");
        const settings = await readSettings();
        const entry: RecentEntry = {
          path: filePath,
          name: name.trim().slice(0, NAME_MAX_LENGTH),
          opened_at: deps.now().toISOString(),
        };
        const others = entries(settings).filter((e) => key(e.path) !== key(filePath));
        const recent = [entry, ...others].slice(0, RECENT_LIMIT);
        await write(settings, recent);
        return withMissing(recent);
      }),

    remove: (filePath: unknown) =>
      serial(async () => {
        if (typeof filePath !== "string") throw new Error("Not a project file path");
        const settings = await readSettings();
        const recent = entries(settings).filter((e) => key(e.path) !== key(filePath));
        await write(settings, recent);
        return withMissing(recent);
      }),
  };
}

export type RecentStore = ReturnType<typeof createRecentStore>;
