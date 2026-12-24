import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import { DXF, ZIP, safeName, saveDrawingFile } from "./saveDrawingFiles.js";

const DXF_BYTES = new TextEncoder().encode("  0\nSECTION\n  2\nHEADER\n");
const ZIP_BYTES = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x14, 0x00]);

function deps(choice: { canceled: boolean; filePath?: string }) {
  return {
    showSaveDialog: vi.fn(() => Promise.resolve(choice)),
    writeFile: vi.fn(() => Promise.resolve()),
    defaultDir: path.join("C:", "Users", "me", "Documents"),
  };
}

describe("saveDrawingFile", () => {
  it("saves a DXF with its filter in the default folder", async () => {
    const d = deps({ canceled: false, filePath: "D:/jobs/B1.dxf" });
    await expect(
      saveDrawingFile(DXF, d, "Block A – B1+B2 – 2026-12-24", DXF_BYTES),
    ).resolves.toEqual({ saved: true, path: "D:/jobs/B1.dxf" });
    expect(d.showSaveDialog).toHaveBeenCalledWith({
      title: "Save drawing as DXF",
      defaultPath: path.join(d.defaultDir, "Block A – B1+B2 – 2026-12-24.dxf"),
      filters: [{ name: "DXF drawing", extensions: ["dxf"] }],
    });
    expect(d.writeFile).toHaveBeenCalledWith("D:/jobs/B1.dxf", DXF_BYTES);
  });

  it("saves a ZIP; writes nothing when cancelled", async () => {
    const d = deps({ canceled: false, filePath: "D:/jobs/all.zip" });
    await saveDrawingFile(ZIP, d, "drawings.zip", ZIP_BYTES);
    expect(d.writeFile).toHaveBeenCalledWith("D:/jobs/all.zip", ZIP_BYTES);
    const cancelled = deps({ canceled: true });
    await expect(saveDrawingFile(ZIP, cancelled, "x", ZIP_BYTES)).resolves.toEqual({
      saved: false,
    });
    expect(cancelled.writeFile).not.toHaveBeenCalled();
  });

  it("refuses bytes that do not start as the engine's file, before the dialog", async () => {
    const d = deps({ canceled: false, filePath: "D:/x" });
    await expect(saveDrawingFile(DXF, d, "x", ZIP_BYTES)).rejects.toThrow("not a DXF file");
    await expect(saveDrawingFile(ZIP, d, "x", DXF_BYTES)).rejects.toThrow("not a ZIP file");
    await expect(saveDrawingFile(ZIP, d, "x", "PK")).rejects.toThrow("not a ZIP file");
    expect(d.showSaveDialog).not.toHaveBeenCalled();
  });

  it("cleans the file name", () => {
    expect(safeName(DXF, "../a:b?.DXF")).toBe("-a-b-.DXF");
    expect(safeName(ZIP, " . ")).toBe("drawings.zip");
    expect(safeName(DXF, 42)).toBe("drawing.dxf");
    expect(safeName(ZIP, "Block A")).toBe("Block A.zip");
  });
});
