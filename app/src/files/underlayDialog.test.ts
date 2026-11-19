import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import { chooseUnderlayDrawing, type UnderlayDialogDeps } from "./underlayDialog.js";

const DOCS = path.resolve("Documents");
const PLAN = path.resolve("drawings", "plan.dxf");

function deps(result: { canceled: boolean; filePaths: string[] }) {
  return {
    showOpenDialog: vi.fn(() => Promise.resolve(result)),
    defaultDir: DOCS,
  } satisfies UnderlayDialogDeps;
}

describe("chooseUnderlayDrawing", () => {
  it("opens the dialog with DXF first and all files, in the default folder", async () => {
    const d = deps({ canceled: false, filePaths: [PLAN] });
    await expect(chooseUnderlayDrawing(d)).resolves.toEqual({ chosen: true, path: PLAN });
    expect(d.showOpenDialog).toHaveBeenCalledWith({
      title: "Import DXF underlay",
      defaultPath: DOCS,
      filters: [
        { name: "DXF drawing", extensions: ["dxf"] },
        { name: "All files", extensions: ["*"] },
      ],
      properties: ["openFile"],
    });
  });

  it("passes a DWG on, so the engine can explain Save As DXF", async () => {
    const dwg = path.resolve("drawings", "plan.dwg");
    const d = deps({ canceled: false, filePaths: [dwg] });
    await expect(chooseUnderlayDrawing(d)).resolves.toEqual({ chosen: true, path: dwg });
  });

  it("returns nothing when cancelled or empty", async () => {
    await expect(chooseUnderlayDrawing(deps({ canceled: true, filePaths: [] }))).resolves.toEqual({
      chosen: false,
    });
    await expect(chooseUnderlayDrawing(deps({ canceled: false, filePaths: [] }))).resolves.toEqual({
      chosen: false,
    });
  });

  it("refuses a relative path", async () => {
    const d = deps({ canceled: false, filePaths: ["plan.dxf"] });
    await expect(chooseUnderlayDrawing(d)).rejects.toThrow("Choose a drawing file");
  });
});
