// Window chrome (unit 3.5g-1, founder): on Windows and Linux there is no native title bar or
// menu; the renderer's top bar is the drag region and the native minimise / maximise / close
// buttons (with Windows snap layouts) are drawn by the title bar overlay, whose colours follow
// the app theme. macOS keeps its native title bar and menu. Pure helpers, tested without
// Electron.

/** Height of the renderer's top bar in CSS px; the overlay buttons fill it. */
export const TITLE_BAR_HEIGHT_PX = 40;

export interface OverlayColours {
  color: string; // background
  symbolColor: string; // button glyphs
}

// The theme tokens the window needs before the page has loaded (spec 28): `bg/canvas` for
// the window background, `bg/surface` / `text/primary` for the overlay. The page sends its own after.
export const INITIAL_OVERLAY: OverlayColours = { color: "#FFFFFF", symbolColor: "#1A1F24" };
const DARK_OVERLAY: OverlayColours = { color: "#1E2228", symbolColor: "#E6E9EC" };
const BACKGROUND = { light: "#EEF1F4", dark: "#15181C" } as const;

/** The window's starting colours in the saved theme, so it never opens light then turns
 * dark (unit 3.5g-3). */
export function startColours(dark: boolean): { backgroundColor: string; overlay: OverlayColours } {
  return dark
    ? { backgroundColor: BACKGROUND.dark, overlay: DARK_OVERLAY }
    : { backgroundColor: BACKGROUND.light, overlay: INITIAL_OVERLAY };
}

const HEX_COLOUR = /^#[0-9a-fA-F]{6}$/;

/** BrowserWindow options for the window chrome on this platform. */
export function chromeOptions(
  platform: NodeJS.Platform,
  dark = false,
): {
  backgroundColor: string;
  titleBarStyle?: "hidden";
  titleBarOverlay?: OverlayColours & { height: number };
} {
  const { backgroundColor, overlay } = startColours(dark);
  if (platform === "darwin") return { backgroundColor };
  return {
    backgroundColor,
    titleBarStyle: "hidden",
    titleBarOverlay: { ...overlay, height: TITLE_BAR_HEIGHT_PX },
  };
}

/** Whether the platform has the native menu bar (only macOS keeps it). */
export function keepsNativeMenu(platform: NodeJS.Platform): boolean {
  return platform === "darwin";
}

/** The overlay colours sent by the renderer, checked; null for anything else. */
export function readOverlayColours(value: unknown): OverlayColours | null {
  if (typeof value !== "object" || value === null) return null;
  const { color, symbolColor } = value as Record<string, unknown>;
  if (typeof color !== "string" || typeof symbolColor !== "string") return null;
  if (!HEX_COLOUR.test(color) || !HEX_COLOUR.test(symbolColor)) return null;
  return { color, symbolColor };
}

export interface KeyInput {
  type: string;
  key: string;
  control: boolean;
  meta: boolean;
  shift: boolean;
  alt: boolean;
}

/** Development keys that came with the native menu: Ctrl+Shift+I devtools, Ctrl+R reload.
 * Never in a packaged app. */
export function devShortcut(input: KeyInput, packaged: boolean): "devtools" | "reload" | null {
  if (packaged || input.type !== "keyDown" || input.alt) return null;
  const ctrl = input.control || input.meta;
  if (!ctrl) return null;
  const key = input.key.toLowerCase();
  if (input.shift && key === "i") return "devtools";
  if (!input.shift && key === "r") return "reload";
  return null;
}
