// The window chrome through the Electron preload (app/src/window/chrome.ts): on Windows and
// Linux the native title bar is hidden; the top bar is the drag region and the overlay's
// minimise / maximise / close buttons take the theme's colours. Outside the desktop app
// (tests, the browser) these do nothing.
import { useEffect } from "react";
import { useTheme } from "../../theme/useTheme";

export interface AppWindowBridge {
  platform: string;
  setOverlay(colours: { color: string; symbolColor: string }): Promise<boolean>;
  quit(): Promise<void>;
}

declare global {
  interface Window {
    appWindow?: AppWindowBridge;
  }
}

/** Exit (File menu): the main process closes the project (saving it) and quits. */
export function quitApp(): void {
  void window.appWindow?.quit();
}

/** The overlay buttons follow the theme: the top bar's `surface` and `text` tokens. */
export function useTitleBarOverlay(): void {
  const { resolved } = useTheme();
  useEffect(() => {
    const bridge = window.appWindow;
    if (!bridge) return;
    // After ThemeProvider's own effect has set data-theme (parent effects run after this one).
    queueMicrotask(() => {
      const style = getComputedStyle(document.documentElement);
      const color = style.getPropertyValue("--token-bg-surface").trim();
      const symbolColor = style.getPropertyValue("--token-text-primary").trim();
      if (color && symbolColor) void bridge.setOverlay({ color, symbolColor });
    });
  }, [resolved]);
}
