import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// WCAG 2.x contrast check on the real token values in src/index.css (Figma tokens, spec 28).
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

const SURFACES = ["bg-canvas", "bg-surface", "bg-subtle"] as const;
const SOFT_STATUS = ["status-ok-soft", "status-fail-soft", "status-warn-soft"] as const;
/** Coloured text tokens (spec 28 follow-up) and the soft fill each can sit on. */
const TEXT_VARIANTS = [
  ["status-ok-text", "status-ok-soft"],
  ["status-warn-text", "status-warn-soft"],
  ["status-fail-text", "status-fail-soft"],
  ["brand-text", "brand-primary-soft"],
] as const;

describe("token contrast (WCAG AA)", () => {
  it("contrast helper matches known WCAG values", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrastRatio("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
  });

  describe.each(["light", "dark"] as const)("%s theme", (theme) => {
    const tokens = themeTokens(theme);
    const ratio = (fg: string, bg: string) => contrastRatio(token(tokens, fg), token(tokens, bg));

    it.each(SURFACES)("primary and secondary text on %s are at least 4.5:1", (surface) => {
      expect(ratio("text-primary", surface)).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      expect(ratio("text-secondary", surface)).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
    });

    it("model explorer on the dark sidebar: label, detail and brand text at least 4.5:1", () => {
      for (const bg of ["bg-sidebar", "bg-sidebar-active"]) {
        for (const fg of ["text-sidebar", "sidebar-text-strong", "sidebar-brand"])
          expect(ratio(fg, bg), `${fg} on ${bg}`).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      }
    });

    it.each(TEXT_VARIANTS)(
      "coloured text %s is at least 4.5:1 on every background it can sit on",
      (variant, soft) => {
        for (const bg of [...SURFACES, "brand-primary-soft", soft])
          expect(ratio(variant, bg), `${variant} on ${bg}`).toBeGreaterThanOrEqual(
            WCAG_AA_NORMAL_TEXT,
          );
      },
    );

    it.each(SOFT_STATUS)(
      "primary text on the soft status background %s is at least 4.5:1",
      (soft) => {
        expect(ratio("text-primary", soft)).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      },
    );

    it("selected row: text and secondary text on the selection tint are at least 4.5:1", () => {
      expect(ratio("text-primary", "brand-primary-soft")).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
      expect(ratio("text-secondary", "brand-primary-soft")).toBeGreaterThanOrEqual(
        WCAG_AA_NORMAL_TEXT,
      );
    });

    it("selected row: the brand bar and focus outline stand out (non-text, at least 3:1)", () => {
      expect(ratio("brand-primary", "brand-primary-soft")).toBeGreaterThanOrEqual(3);
      expect(ratio("brand-primary", "bg-surface")).toBeGreaterThanOrEqual(3);
    });

    it("inverse text on a brand fill (primary button) is at least 4.5:1", () => {
      expect(ratio("text-inverse", "brand-primary")).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
    });

    it("destructive button: fail outline text on surface and on-fail text on a fail fill are at least 4.5:1", () => {
      expect(ratio("status-fail", "bg-surface")).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      // --token-on-fail is the inverse text (white is 3.3:1 on the dark fail red).
      expect(CSS).toContain("--token-on-fail: var(--token-text-inverse);");
      expect(ratio("text-inverse", "status-fail")).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
    });

    it("disabled button: secondary text on canvas is readable (≥ 4.5:1) but dimmer than enabled text", () => {
      const disabled = ratio("text-secondary", "bg-canvas");
      expect(disabled).toBeGreaterThanOrEqual(WCAG_AA_NORMAL_TEXT);
      expect(disabled).toBeLessThan(ratio("text-primary", "bg-surface"));
    });
  });

  it("every deprecated alias and role names a token defined in both themes", () => {
    const light = themeTokens("light");
    const dark = themeTokens("dark");
    const named = [...CSS.matchAll(/--token-[\w-]+:\s*var\(--token-([\w-]+)\)/g)].map((m) => m[1]);
    const roles = new Set(
      [...CSS.matchAll(/--token-([\w-]+):\s*var\(--token-[\w-]+\)/g)].map((m) => m[1]),
    );
    expect(named.length).toBeGreaterThan(15);
    for (const name of named) {
      if (!name || roles.has(name)) continue;
      expect(light.has(name), name).toBe(true);
      expect(dark.has(name), name).toBe(true);
    }
  });
});
