import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { allowInlineStylesInCsp, devCspPlugin, DEV_STYLE_SRC } from "./devCsp";

const indexHtml = readFileSync(join(import.meta.dirname, "index.html"), "utf8");

describe("devCsp", () => {
  it("adds inline style-src to the real index.html CSP and keeps the rest", () => {
    const html = allowInlineStylesInCsp(indexHtml);
    const policy = /content="([^"]*)"/.exec(html.slice(html.indexOf("Content-Security-Policy")));
    expect(policy?.[1]).toBe(
      `default-src 'self'; connect-src 'self' http://127.0.0.1:*; ${DEV_STYLE_SRC}`,
    );
  });

  it("only runs on the dev server, so production keeps the strict CSP", () => {
    expect(devCspPlugin().apply).toBe("serve");
  });

  it("fails loudly if the CSP meta tag is missing", () => {
    expect(() => allowInlineStylesInCsp("<html></html>")).toThrow(/not found/);
  });
});
