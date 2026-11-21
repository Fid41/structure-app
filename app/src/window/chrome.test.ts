import { describe, expect, it } from "vitest";
import {
  INITIAL_OVERLAY,
  TITLE_BAR_HEIGHT_PX,
  chromeOptions,
  devShortcut,
  keepsNativeMenu,
  readOverlayColours,
  type KeyInput,
} from "./chrome";

const key = (over: Partial<KeyInput>): KeyInput => ({
  type: "keyDown",
  key: "a",
  control: false,
  meta: false,
  shift: false,
  alt: false,
  ...over,
});

describe("window chrome", () => {
  it("hides the native title bar with an overlay on Windows and Linux, not on macOS", () => {
    for (const platform of ["win32", "linux"] as const) {
      expect(chromeOptions(platform)).toEqual({
        backgroundColor: "#F7F8FA",
        titleBarStyle: "hidden",
        titleBarOverlay: { ...INITIAL_OVERLAY, height: TITLE_BAR_HEIGHT_PX },
      });
      expect(keepsNativeMenu(platform)).toBe(false);
    }
    expect(chromeOptions("darwin")).toEqual({ backgroundColor: "#F7F8FA" });
    expect(keepsNativeMenu("darwin")).toBe(true);
  });

  it("opens in the saved theme's colours, so a dark theme never starts light (3.5g-3)", () => {
    // The dark `bg`, `surface` and `text` tokens (ui-context.md §2).
    expect(chromeOptions("win32", true)).toEqual({
      backgroundColor: "#0F1316",
      titleBarStyle: "hidden",
      titleBarOverlay: { color: "#171C20", symbolColor: "#E6E9EC", height: TITLE_BAR_HEIGHT_PX },
    });
    expect(chromeOptions("darwin", true)).toEqual({ backgroundColor: "#0F1316" });
  });

  it("accepts only #RRGGBB overlay colours from the renderer", () => {
    expect(readOverlayColours({ color: "#171C20", symbolColor: "#E6E9EC" })).toEqual({
      color: "#171C20",
      symbolColor: "#E6E9EC",
    });
    for (const bad of [
      null,
      "#fff",
      { color: "#FFF", symbolColor: "#000000" },
      { color: "red", symbolColor: "#000000" },
      { color: "#FFFFFF" },
      { color: "#FFFFFF", symbolColor: "#000000; x" },
    ])
      expect(readOverlayColours(bad)).toBeNull();
  });

  it("keeps Ctrl+Shift+I and Ctrl+R in development only", () => {
    expect(devShortcut(key({ key: "I", control: true, shift: true }), false)).toBe("devtools");
    expect(devShortcut(key({ key: "r", control: true }), false)).toBe("reload");
    expect(devShortcut(key({ key: "r", meta: true }), false)).toBe("reload");
    expect(devShortcut(key({ key: "r", control: true }), true)).toBeNull(); // packaged
    expect(devShortcut(key({ key: "I", control: true, shift: true }), true)).toBeNull();
    expect(devShortcut(key({ key: "r", control: true, shift: true }), false)).toBeNull();
    expect(devShortcut(key({ key: "r" }), false)).toBeNull();
    expect(devShortcut(key({ key: "r", control: true, alt: true }), false)).toBeNull();
    expect(devShortcut(key({ key: "r", control: true, type: "keyUp" }), false)).toBeNull();
    // Ctrl+C / Ctrl+V / Ctrl+A stay with the text fields.
    for (const k of ["c", "v", "x", "a", "z"])
      expect(devShortcut(key({ key: k, control: true }), false)).toBeNull();
  });
});
