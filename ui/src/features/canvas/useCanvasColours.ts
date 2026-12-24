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
  /** The selected grid or element. */
  accent: string;
  /** Element status colours (meaning only; always paired with a glyph or label). */
  status: { pass: string; fail: string; out_of_date: string; not_designed: string };
  /** Coloured text (labels, glyphs, load figures): the -text variants (spec 28). */
  accentText: string;
  statusText: { pass: string; fail: string; out_of_date: string; not_designed: string };
}

function readColours(theme: string): CanvasColours {
  const style = getComputedStyle(document.documentElement);
  const token = (name: string) => style.getPropertyValue(name).trim();
  return {
    theme,
    grid: token("--token-text-secondary"),
    text: token("--token-text-primary"),
    background: token("--token-bg-canvas"),
    accent: token("--token-brand-primary"),
    status: {
      pass: token("--token-status-ok"),
      fail: token("--token-status-fail"),
      out_of_date: token("--token-status-warn"),
      not_designed: token("--token-text-secondary"),
    },
    accentText: token("--token-brand-text"),
    statusText: {
      pass: token("--token-status-ok-text"),
      fail: token("--token-status-fail-text"),
      out_of_date: token("--token-status-warn-text"),
      not_designed: token("--token-text-secondary"),
    },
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
