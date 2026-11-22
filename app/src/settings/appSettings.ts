// App settings (unit 3.5g-3): this computer's preferences, kept under "app" in
// `app-settings.json` in Electron's userData folder, beside the recent-projects list (the
// other keys are kept). Not in any project. Read once at start-up so the renderer gets them
// synchronously (no theme flash); every change is validated, merged and written atomically
// in the queue the recent list shares. The file system is passed in for tests.

import { readSettingsFile, type SettingsFileReadDeps } from "./settingsFile.js";

export type ThemeSetting = "light" | "dark" | "system";
export type LengthUnitSetting = "mm" | "m";
export type CodeSetting = "BS8110" | "EC2";

export interface AppSettings {
  theme: ThemeSetting; // "system" = follow Windows
  default_length_unit: LengthUnitSetting; // for new projects
  default_code: CodeSetting; // for new projects
  /** Edition (BS 8110) or National Annex (EC2) for new projects, by code; missing = the
   * engine's default. The engine checks the value when the project is created. */
  default_edition: Partial<Record<CodeSetting, string>>;
  show_start_screen: boolean; // false: reopen the last project on launch
}

export const APP_DEFAULTS: AppSettings = {
  theme: "light",
  default_length_unit: "mm",
  default_code: "BS8110",
  default_edition: {},
  show_start_screen: true,
};

const EDITION_MAX_LENGTH = 64;
const THEMES = new Set(["light", "dark", "system"]);
const UNITS = new Set(["mm", "m"]);
const CODES = new Set(["BS8110", "EC2"]);

/** The valid fields of `value` (unknown or bad ones dropped). */
export function readAppSettings(value: unknown): Partial<AppSettings> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return {};
  const raw = value as Record<string, unknown>;
  const out: Partial<AppSettings> = {};
  if (typeof raw["theme"] === "string" && THEMES.has(raw["theme"]))
    out.theme = raw["theme"] as ThemeSetting;
  const unit = raw["default_length_unit"];
  if (typeof unit === "string" && UNITS.has(unit))
    out.default_length_unit = unit as LengthUnitSetting;
  const code = raw["default_code"];
  if (typeof code === "string" && CODES.has(code)) out.default_code = code as CodeSetting;
  const editions = raw["default_edition"];
  if (typeof editions === "object" && editions !== null && !Array.isArray(editions)) {
    const kept: Partial<Record<CodeSetting, string>> = {};
    for (const [key, edition] of Object.entries(editions as Record<string, unknown>)) {
      if (CODES.has(key) && typeof edition === "string" && edition.length <= EDITION_MAX_LENGTH)
        kept[key as CodeSetting] = edition;
    }
    out.default_edition = kept;
  }
  if (typeof raw["show_start_screen"] === "boolean")
    out.show_start_screen = raw["show_start_screen"];
  return out;
}

export interface SettingsFileDeps extends SettingsFileReadDeps {
  readFile(filePath: string): Promise<string>;
  writeFile(filePath: string, data: string): Promise<void>;
  rename(from: string, to: string): Promise<void>;
  settingsPath: string;
  /** The queue shared with the recent list (one write at a time on the file). */
  serial<T>(action: () => Promise<T>): Promise<T>;
}

function fileObject(text: string): Record<string, unknown> {
  try {
    const parsed: unknown = JSON.parse(text);
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : {};
  } catch {
    return {};
  }
}

/** The settings in the file's text (missing or corrupt → defaults). */
export function appSettingsFrom(text: string | null): AppSettings {
  return { ...APP_DEFAULTS, ...readAppSettings(text === null ? null : fileObject(text)["app"]) };
}

export function createAppSettingsStore(deps: SettingsFileDeps, initial: AppSettings) {
  let current = initial;
  return {
    /** As read at start-up, then as last saved (the renderer reads this synchronously). */
    current: () => current,
    /** Merge the valid fields of `patch`, write, and return the settings. */
    update: (patch: unknown) =>
      deps.serial(async () => {
        // Missing → new file; unreadable → an error and nothing written (settingsFile.ts).
        const file = await readSettingsFile(deps);
        const next = { ...appSettingsFrom(JSON.stringify(file)), ...readAppSettings(patch) };
        const temp = `${deps.settingsPath}.tmp`;
        await deps.writeFile(temp, JSON.stringify({ ...file, app: next }, null, 2));
        await deps.rename(temp, deps.settingsPath);
        current = next;
        return next;
      }),
  };
}

/** One operation at a time on the settings file (shared by the recent list and these). */
export function createSerial(): <T>(action: () => Promise<T>) => Promise<T> {
  let queue: Promise<unknown> = Promise.resolve();
  return <T>(action: () => Promise<T>): Promise<T> => {
    const next = queue.then(action, action);
    queue = next.catch(() => undefined);
    return next;
  };
}
