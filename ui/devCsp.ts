import type { Plugin } from "vite";

/**
 * The Vite dev server injects CSS as inline <style> tags, which the strict CSP in
 * index.html (default-src 'self') blocks, so no styles apply in `npm run dev`.
 * Dev only: allow inline styles. Production builds link a CSS file and keep the strict CSP.
 */
export const DEV_STYLE_SRC = "style-src 'self' 'unsafe-inline'";

const CSP_META = /(http-equiv="Content-Security-Policy"\s+content=")([^"]*)(")/;

export function allowInlineStylesInCsp(html: string): string {
  if (!CSP_META.test(html)) {
    throw new Error("devCsp: Content-Security-Policy meta tag not found in index.html");
  }
  return html.replace(CSP_META, (_match, start: string, policy: string, end: string) => {
    return `${start}${policy}; ${DEV_STYLE_SRC}${end}`;
  });
}

export function devCspPlugin(): Plugin {
  return {
    name: "structureapp-dev-csp",
    apply: "serve",
    transformIndexHtml: allowInlineStylesInCsp,
  };
}
