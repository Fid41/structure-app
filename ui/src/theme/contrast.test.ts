import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// WCAG 2.x contrast check on the real token values in src/index.css (ui-context.md §2).
const CSS = readFileSync(join(import.meta.dirname, "..", "index.css"), "utf8");
const WCAG_AA_NORMAL_TEXT = 4.5;

function themeTokens(theme: "light" | "dark"): Map<string, string> {
  const block = new RegExp(`\\[data-theme="${theme}"\\]\\s*\\{([^}]*)\\}`).exec(CSS);
  if (!block?.[1]) throw new Error(`No [data-theme="${theme}"] block in index.css`);
  const tokens = new Map<string, string>();
  for (const match of block[1].matchAll(/--token-([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)) {
    const [, name, hex] = match;
    if (name && hex) tokens.set(name, hex);
  }
  return tokens;
}

function relativeLuminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r = 0, g = 0, b = 0] = channels.map((c) =>
    c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05);
}

function token(tokens: Map<string, string>, name: string): string {
  const value = tokens.get(name);
  if (!value) throw new Error(`Token --token-${name} missing`);
  return value;
}

describe("token contrast (WCAG AA)", () => {
  it("contrast helper matches known WCAG values", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrastRatio("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
  });

  describe.each(["light", "dark"] as const)("%s theme", (theme) => {
    const tokens = themeTokens(theme);

    it("selected row: text and muted text on the selection tint are at least 4.5:1", () => {
      const selection = token(tokens, "selection");
      expect(contrastRatio(token(tokens, "text"), selection)).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
      expect(contrastRatio(token(tokens, "text-muted"), selection)).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
    });

    it("selected row: the accent bar and focus outline stand out (non-text, at least 3:1)", () => {
      const accent = token(tokens, "accent");
      expect(contrastRatio(accent, token(tokens, "selection"))).toBeGreaterThanOrEqual(3);
      expect(contrastRatio(accent, token(tokens, "surface"))).toBeGreaterThanOrEqual(3);
    });

    it("on-accent text on an accent fill is at least 4.5:1", () => {
      const ratio = contrastRatio(token(tokens, "on-accent"), token(tokens, "accent"));
      expect(ratio).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
    });

    it("danger button: danger text on surface and on-accent text on a danger fill are at least 4.5:1", () => {
      const danger = token(tokens, "danger");
      expect(contrastRatio(danger, token(tokens, "surface"))).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
      expect(contrastRatio(token(tokens, "on-accent"), danger)).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
    });

    it("disabled button: muted text on bg is readable (≥ 4.5:1) but dimmer than enabled text", () => {
      const disabled = contrastRatio(token(tokens, "text-muted"), token(tokens, "bg"));
      expect(disabled).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      expect(disabled).toBeLessThan(contrastRatio(token(tokens, "text"), token(tokens, "surface")));
    });

    it("disabled field: muted text on the bg token is readable (≥ 4.5:1)", () => {
      const ratio = contrastRatio(token(tokens, "text-muted"), token(tokens, "bg"));
      expect(ratio).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
    });
  });
});
