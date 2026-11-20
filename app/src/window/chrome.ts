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

// The light theme's `surface` and `text` tokens (ui-context.md §2): the overlay before the
// renderer has sent the theme's colours.
export const INITIAL_OVERLAY: OverlayColours = { color: "#FFFFFF", symbolColor: "#14181C" };

const HEX_COLOUR = /^#[0-9a-fA-F]{6}$/;

/** BrowserWindow options for the window chrome on this platform. */
export function chromeOptions(platform: NodeJS.Platform): {
  titleBarStyle?: "hidden";
  titleBarOverlay?: OverlayColours & { height: number };
} {
  if (platform === "darwin") return {};
  return {
    titleBarStyle: "hidden",
    titleBarOverlay: { ...INITIAL_OVERLAY, height: TITLE_BAR_HEIGHT_PX },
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
