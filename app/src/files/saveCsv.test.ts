import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import { isCsv, safeCsvName, saveCsv } from "./saveCsv.js";

const CSV = new Uint8Array([0xef, 0xbb, 0xbf, ...new TextEncoder().encode("Column loads\r\n")]);

function deps(choice: { canceled: boolean; filePath?: string }) {
  return {
    showSaveDialog: vi.fn(() => Promise.resolve(choice)),
    writeFile: vi.fn(() => Promise.resolve()),
    defaultDir: path.join("C:", "Users", "me", "Documents"),
  };
}

describe("saveCsv", () => {
  it("opens the dialog with the CSV name in the default folder and writes the bytes", async () => {
    const d = deps({ canceled: false, filePath: "D:/jobs/loads.csv" });
    await expect(saveCsv(d, "Block A-column-loads.csv", CSV)).resolves.toEqual({
      saved: true,
      path: "D:/jobs/loads.csv",
    });
    expect(d.showSaveDialog).toHaveBeenCalledWith({
      title: "Save column loads",
      defaultPath: path.join(d.defaultDir, "Block A-column-loads.csv"),
      filters: [{ name: "CSV", extensions: ["csv"] }],
    });
    expect(d.writeFile).toHaveBeenCalledWith("D:/jobs/loads.csv", CSV);
  });

  it("writes nothing when cancelled and refuses data without the BOM", async () => {
    const d = deps({ canceled: true });
    await expect(saveCsv(d, "x.csv", CSV)).resolves.toEqual({ saved: false });
    expect(d.writeFile).not.toHaveBeenCalled();
    await expect(saveCsv(d, "x.csv", new TextEncoder().encode("a,b"))).rejects.toThrow(
      "not a CSV file",
    );
    expect(isCsv("text")).toBe(false);
  });

  it("cleans the file name", () => {
    expect(safeCsvName(" .a:b?/c ")).toBe("a-b--c.csv");
    expect(safeCsvName("loads")).toBe("loads.csv");
    expect(safeCsvName(7)).toBe("column-loads.csv");
    expect(safeCsvName("  ")).toBe("column-loads.csv");
  });
});
