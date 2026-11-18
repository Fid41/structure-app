import { useMemo, useSyncExternalStore } from "react";

export interface CanvasColours {
  /** The `data-theme` the colours were read under. */
  theme: string;
  /** Grid lines, bubbles and dimensions: the theme grey. */
  grid: string;
  /** Bubble labels and dimension text. */
  text: string;
  /** Bubble fill, so labels read over the lines. */
  background: string;
  /** The selected grid. */
  accent: string;
}

function readColours(theme: string): CanvasColours {
  const style = getComputedStyle(document.documentElement);
  const token = (name: string) => style.getPropertyValue(name).trim();
  return {
    theme,
    grid: token("--token-text-muted"),
    text: token("--token-text"),
    background: token("--token-bg"),
    accent: token("--token-accent"),
  };
}

function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  return () => observer.disconnect();
}

const shownTheme = () => document.documentElement.dataset.theme ?? "";

/**
 * Canvas colours from the theme tokens (index.css). Konva draws on a <canvas>, which
 * cannot use the Tailwind classes, so the CSS variables are read, and read again whenever
 * ThemeProvider changes `data-theme` on <html>.
 */
export function useCanvasColours(): CanvasColours {
  const theme = useSyncExternalStore(subscribe, shownTheme);
  return useMemo(() => readColours(theme), [theme]);
}
