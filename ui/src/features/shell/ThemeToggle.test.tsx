import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { THEME_STORAGE_KEY } from "../../theme/themeStorage";
import { ThemeToggle } from "./ThemeToggle";

const htmlTheme = () => document.documentElement.dataset.theme;

describe("ThemeToggle", () => {
  it("cycles Light → Dark → System → Light using the ThemeProvider", () => {
    render(<ThemeToggle />, { wrapper: AppProviders });

    const button = screen.getByRole("button", { name: "Theme: Light (switch to Dark)" });
    expect(htmlTheme()).toBe("light");

    fireEvent.click(button);
    expect(screen.getByRole("button", { name: "Theme: Dark (switch to System)" })).toBe(button);
    expect(htmlTheme()).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    fireEvent.click(button);
    expect(screen.getByRole("button", { name: "Theme: System (switch to Light)" })).toBe(button);
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");

    fireEvent.click(button);
    expect(screen.getByRole("button", { name: "Theme: Light (switch to Dark)" })).toBe(button);
    expect(htmlTheme()).toBe("light");
  });

  it("shows the current mode in a tooltip on focus", async () => {
    render(<ThemeToggle />, { wrapper: AppProviders });
    fireEvent.focus(screen.getByRole("button", { name: /^Theme:/ }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Theme: Light");
  });
});
