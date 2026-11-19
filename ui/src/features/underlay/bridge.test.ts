import { afterEach, describe, expect, it, vi } from "vitest";
import { chooseUnderlayDrawing } from "./bridge";

afterEach(() => {
  delete window.underlayFiles;
});

describe("chooseUnderlayDrawing", () => {
  it("returns the drawing chosen in the native dialog", async () => {
    const chooseDrawing = vi.fn(() =>
      Promise.resolve({ chosen: true as const, path: "C:/drawings/plan.dxf" }),
    );
    window.underlayFiles = { chooseDrawing };
    await expect(chooseUnderlayDrawing()).resolves.toEqual({
      chosen: true,
      path: "C:/drawings/plan.dxf",
    });
    expect(chooseDrawing).toHaveBeenCalledOnce();
  });

  it("rejects outside the desktop app", async () => {
    await expect(chooseUnderlayDrawing()).rejects.toThrow(
      "Importing a drawing needs the desktop app",
    );
  });
});
