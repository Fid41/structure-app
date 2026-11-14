import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import { isPdf, safePdfName, savePdf, type SavePdfDeps } from "./savePdf.js";

const PDF = new TextEncoder().encode("%PDF-1.4\n...");

function deps(choice: { canceled: boolean; filePath?: string }): SavePdfDeps & {
  showSaveDialog: ReturnType<typeof vi.fn>;
  writeFile: ReturnType<typeof vi.fn>;
} {
  return {
    showSaveDialog: vi.fn(() => Promise.resolve(choice)),
    writeFile: vi.fn(() => Promise.resolve()),
    defaultDir: path.join("C:", "Users", "me", "Documents"),
  };
}

describe("savePdf", () => {
  it("opens the dialog with the PDF name in the default folder and writes the bytes", async () => {
    const d = deps({ canceled: false, filePath: "D:/jobs/B1.pdf" });
    await expect(savePdf(d, "B1-calc-sheet.pdf", PDF)).resolves.toEqual({
      saved: true,
      path: "D:/jobs/B1.pdf",
    });
    expect(d.showSaveDialog).toHaveBeenCalledWith({
      title: "Save calc sheet",
      defaultPath: path.join(d.defaultDir, "B1-calc-sheet.pdf"),
      filters: [{ name: "PDF", extensions: ["pdf"] }],
    });
    expect(d.writeFile).toHaveBeenCalledWith("D:/jobs/B1.pdf", PDF);
  });

  it("writes nothing when the dialog is cancelled", async () => {
    const d = deps({ canceled: true });
    await expect(savePdf(d, "B1.pdf", PDF)).resolves.toEqual({ saved: false });
    expect(d.writeFile).not.toHaveBeenCalled();
  });

  it("refuses data that is not a PDF without opening the dialog", async () => {
    const d = deps({ canceled: false, filePath: "x.pdf" });
    for (const bad of [new TextEncoder().encode("<html>"), "%PDF-1.4", null, new Uint8Array()]) {
      await expect(savePdf(d, "B1.pdf", bad)).rejects.toThrow("not a PDF");
    }
    expect(d.showSaveDialog).not.toHaveBeenCalled();
  });
});

describe("safePdfName", () => {
  it("keeps a plain name and adds .pdf when missing", () => {
    expect(safePdfName("B1-calc-sheet.pdf")).toBe("B1-calc-sheet.pdf");
    expect(safePdfName("B1-calc-sheet")).toBe("B1-calc-sheet.pdf");
  });

  it("removes folders and characters Windows rejects", () => {
    expect(safePdfName("..\\..\\evil/B1.pdf")).toBe("-..-evil-B1.pdf");
    expect(safePdfName("C:\\jobs\\B1.pdf")).toBe("C--jobs-B1.pdf");
    expect(safePdfName('B<1>:"|?*.pdf')).toBe("B-1------.pdf");
  });

  it("falls back for empty or non-string names", () => {
    expect(safePdfName("")).toBe("calc-sheet.pdf");
    expect(safePdfName(" .. ")).toBe("calc-sheet.pdf");
    expect(safePdfName(42)).toBe("calc-sheet.pdf");
  });
});

describe("isPdf", () => {
  it("accepts bytes starting with %PDF-", () => {
    expect(isPdf(PDF)).toBe(true);
    expect(isPdf(new TextEncoder().encode("%PDF"))).toBe(false);
  });
});
