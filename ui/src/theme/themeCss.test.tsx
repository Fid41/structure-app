import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ThemeToggle } from "../features/shell/ThemeToggle";
import { AppProviders } from "../test/AppProviders";

// The real token CSS. Vitest stubs CSS imports, so read the file and inject it.
const tokenCss = readFileSync(join(import.meta.dirname, "..", "index.css"), "utf8");
const PROBE_RULE =
  "[data-probe] { background-color: var(--token-bg); } [data-ink] { color: var(--token-text); background-color: var(--token-surface); }";

let style: HTMLStyleElement;

beforeEach(() => {
  style = document.createElement("style");
  style.textContent = `${tokenCss}\n${PROBE_RULE}`;
  document.head.append(style);
});

afterEach(() => {
  style.remove();
});

function background(element: Element): string {
  return getComputedStyle(element).backgroundColor;
}

describe("theme CSS", () => {
  it("selecting dark sets data-theme on the document root and changes the background", () => {
    render(
      <div data-probe data-testid="app">
        <ThemeToggle />
      </div>,
      { wrapper: AppProviders },
    );
    const app = screen.getByTestId("app");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(background(app)).toBe("rgb(238, 241, 244)");

    fireEvent.click(screen.getByRole("button", { name: "Theme: Light (switch to Dark)" }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(background(app)).toBe("rgb(21, 24, 28)");
  });

  it("still lets a nested data-theme scope override the root (dev components page)", () => {
    render(
      <div data-theme="dark" data-probe data-testid="dark-scope">
        <div data-theme="light" data-probe data-testid="light-scope" />
      </div>,
      { wrapper: AppProviders },
    );
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(background(screen.getByTestId("dark-scope"))).toBe("rgb(21, 24, 28)");
    expect(background(screen.getByTestId("light-scope"))).toBe("rgb(238, 241, 244)");
  });

  it("the model explorer is on the dark sidebar in both themes; aliases resolve there too", () => {
    render(<div data-sidebar data-ink data-testid="sidebar" />, { wrapper: AppProviders });
    const sidebar = screen.getByTestId("sidebar");
    // light theme: bg/sidebar #1c2128, labels in the dark-theme primary text #e6e9ec
    expect(getComputedStyle(sidebar).backgroundColor).toBe("rgb(28, 33, 40)");
    expect(getComputedStyle(sidebar).color).toBe("rgb(230, 233, 236)");
    document.documentElement.dataset.theme = "dark";
    expect(getComputedStyle(sidebar).backgroundColor).toBe("rgb(17, 20, 24)");
    expect(getComputedStyle(sidebar).color).toBe("rgb(230, 233, 236)");
    delete document.documentElement.dataset.theme;
  });
});
