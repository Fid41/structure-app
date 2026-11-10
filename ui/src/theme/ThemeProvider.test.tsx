import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { installMatchMedia } from "../test/matchMedia";
import { ThemeProvider } from "./ThemeProvider";
import { THEME_STORAGE_KEY, type ThemeMode } from "./themeStorage";
import { useTheme } from "./useTheme";

function Probe() {
  const { mode, resolved, setMode } = useTheme();
  const modes: ThemeMode[] = ["light", "dark", "system"];
  return (
    <div>
      <span data-testid="mode">{mode}</span>
      <span data-testid="resolved">{resolved}</span>
      {modes.map((m) => (
        <button key={m} type="button" onClick={() => setMode(m)}>
          {m}
        </button>
      ))}
    </div>
  );
}

function renderProbe() {
  return render(
    <ThemeProvider>
      <Probe />
    </ThemeProvider>,
  );
}

const htmlTheme = () => document.documentElement.dataset.theme;

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ThemeProvider", () => {
  it("defaults to light, even when the OS is dark", () => {
    installMatchMedia(true);
    renderProbe();

    expect(screen.getByTestId("mode")).toHaveTextContent("light");
    expect(htmlTheme()).toBe("light");
  });

  it("switches to dark and sets data-theme on <html>", () => {
    renderProbe();

    act(() => screen.getByRole("button", { name: "dark" }).click());

    expect(screen.getByTestId("resolved")).toHaveTextContent("dark");
    expect(htmlTheme()).toBe("dark");
  });

  it("persists the choice and restores it on the next start", () => {
    const first = renderProbe();
    act(() => screen.getByRole("button", { name: "dark" }).click());
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    first.unmount();

    renderProbe();

    expect(screen.getByTestId("mode")).toHaveTextContent("dark");
    expect(htmlTheme()).toBe("dark");
  });

  it("system mode follows the OS setting and its changes", () => {
    const media = installMatchMedia(false);
    window.localStorage.setItem(THEME_STORAGE_KEY, "system");
    renderProbe();
    expect(htmlTheme()).toBe("light");

    act(() => media.setMatches(true));

    expect(screen.getByTestId("mode")).toHaveTextContent("system");
    expect(screen.getByTestId("resolved")).toHaveTextContent("dark");
    expect(htmlTheme()).toBe("dark");
  });

  it("falls back to light for an invalid stored value", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "purple");
    renderProbe();

    expect(screen.getByTestId("mode")).toHaveTextContent("light");
  });

  it("falls back to light and keeps working when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    renderProbe();
    expect(screen.getByTestId("mode")).toHaveTextContent("light");

    act(() => screen.getByRole("button", { name: "dark" }).click());

    expect(htmlTheme()).toBe("dark");
  });

  it("useTheme throws outside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(() => render(<Probe />)).toThrow("useTheme must be used inside <ThemeProvider>");
  });
});
