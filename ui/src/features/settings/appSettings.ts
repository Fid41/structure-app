// App settings (unit 3.5g-3): this computer's preferences, saved by the main process in
// userData/app-settings.json (app/src/settings/appSettings.ts) and handed to the page
// synchronously by the preload. Outside the desktop app (tests, the browser) they live in
// localStorage. The theme is owned by ThemeProvider (theme/themeStorage.ts uses the same
// bridge); this store holds the rest and whether the Settings window is open.
import { create } from "zustand";
import type { DesignCode, ProjectSettings } from "../project/settingsSchema";
import { choices } from "../project/settingsSchema";

export type ThemeSetting = "light" | "dark" | "system";

export interface AppSettings {
  theme: ThemeSetting;
  default_length_unit: "mm" | "m";
  default_code: DesignCode;
  /** Edition (BS 8110) or National Annex (EC2) for new projects; missing = engine default. */
  default_edition: Partial<Record<DesignCode, string>>;
  show_start_screen: boolean;
}

export interface AppSettingsBridge {
  initial: unknown;
  set(patch: Partial<AppSettings>): Promise<unknown>;
}

declare global {
  interface Window {
    appSettings?: AppSettingsBridge;
  }
}

export const APP_DEFAULTS: AppSettings = {
  theme: "light",
  default_length_unit: "mm",
  default_code: "BS8110",
  default_edition: {},
  show_start_screen: true,
};

export const APP_SETTINGS_STORAGE_KEY = "ui.appSettings";

function fromStorage(): unknown {
  try {
    return JSON.parse(window.localStorage.getItem(APP_SETTINGS_STORAGE_KEY) ?? "null");
  } catch {
    return null;
  }
}

/** The saved settings (the main process validated them; the fallback is checked here). */
export function loadAppSettings(): AppSettings {
  const raw = window.appSettings ? window.appSettings.initial : fromStorage();
  if (typeof raw !== "object" || raw === null) return { ...APP_DEFAULTS };
  const r = raw as Partial<AppSettings>;
  return {
    theme: r.theme === "dark" || r.theme === "system" ? r.theme : "light",
    default_length_unit: r.default_length_unit === "m" ? "m" : "mm",
    default_code: r.default_code === "EC2" ? "EC2" : "BS8110",
    default_edition:
      typeof r.default_edition === "object" && r.default_edition !== null
        ? { ...r.default_edition }
        : {},
    show_start_screen: r.show_start_screen !== false,
  };
}

/** Save a change: through the main process, or localStorage outside the desktop app. */
export function saveAppSettings(next: AppSettings, patch: Partial<AppSettings>): void {
  if (window.appSettings) {
    void window.appSettings.set(patch);
    return;
  }
  try {
    window.localStorage.setItem(APP_SETTINGS_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // not persisted; the in-memory value still applies
  }
}

interface AppSettingsState {
  settings: AppSettings;
  /** The Settings window (File → Settings…, Ctrl+, , the gear). */
  open: boolean;
  setOpen: (open: boolean) => void;
  update: (patch: Partial<AppSettings>) => void;
}

export const useAppSettingsStore = create<AppSettingsState>()((set, get) => ({
  settings: loadAppSettings(),
  open: false,
  setOpen: (open) => set({ open }),
  update: (patch) => {
    const settings = { ...get().settings, ...patch };
    set({ settings });
    saveAppSettings(settings, patch);
  },
}));

/** For tests: read the saved settings again, as at start-up. */
export function reloadAppSettings(): void {
  useAppSettingsStore.setState({ settings: loadAppSettings(), open: false });
}

/** A new project's settings: the engine's defaults with this computer's choices laid over
 * them (unit, code, edition); an edition the engine does not list is left at its default. */
export function withAppDefaults(engine: ProjectSettings, app: AppSettings): ProjectSettings {
  const settings: ProjectSettings = {
    ...engine,
    length_unit: app.default_length_unit,
    code: app.default_code,
  };
  const bs = app.default_edition.BS8110;
  if (bs && choices("BS8110Settings", "edition").includes(bs))
    settings.bs8110 = { ...settings.bs8110, edition: bs as ProjectSettings["bs8110"]["edition"] };
  const na = app.default_edition.EC2;
  if (na && choices("EC2Settings", "national_annex").includes(na))
    settings.ec2 = {
      ...settings.ec2,
      national_annex: na as ProjectSettings["ec2"]["national_annex"],
    };
  return settings;
}
