export type ThemeMode = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "ui.theme";
export const DEFAULT_THEME_MODE: ThemeMode = "light";

function isThemeMode(value: unknown): value is ThemeMode {
  return value === "light" || value === "dark" || value === "system";
}

/** Read the saved mode. In the desktop app it is an app setting (unit 3.5g-3), handed over
 * synchronously at start-up so the theme never flashes; elsewhere localStorage. Missing,
 * invalid or blocked storage falls back to light. */
export function loadThemeMode(): ThemeMode {
  if (window.appSettings) {
    const initial = window.appSettings.initial as { theme?: unknown } | null;
    return isThemeMode(initial?.theme) ? initial.theme : DEFAULT_THEME_MODE;
  }
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : DEFAULT_THEME_MODE;
  } catch {
    return DEFAULT_THEME_MODE;
  }
}

/** Save the mode. A storage failure only loses the preference, never breaks the UI. */
export function saveThemeMode(mode: ThemeMode): void {
  if (window.appSettings) {
    void window.appSettings.set({ theme: mode });
    return;
  }
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, mode);
  } catch {
    // Preference is not persisted; the in-memory mode still applies.
  }
}
