// STRUCTURE_APP_SAVE_PATH_DIR (development only): save dialogs answer with a path in a test
// folder, so real-app checks never drive an OS dialog.
import { tmpdir } from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { autoSaveDialog, devSaveFolder, SAVE_PATH_ENV } from "./devSaveDialog";
import { chooseNewProjectPath } from "./projectDialogs";
import { savePdf } from "./savePdf";

const FOLDER = path.join(tmpdir(), "structure-saves");
const PDF = new TextEncoder().encode("%PDF-1.4 sheet");

describe("devSaveFolder", () => {
  it("uses the folder in a development build", () => {
    expect(devSaveFolder({ [SAVE_PATH_ENV]: FOLDER }, false)).toBe(FOLDER);
    expect(devSaveFolder({ [SAVE_PATH_ENV]: `  ${FOLDER} ` }, false)).toBe(FOLDER);
  });

  it("is ignored in a packaged app, when unset, empty or relative", () => {
    expect(devSaveFolder({ [SAVE_PATH_ENV]: FOLDER }, true)).toBeNull();
    expect(devSaveFolder({}, false)).toBeNull();
    expect(devSaveFolder({ [SAVE_PATH_ENV]: "  " }, false)).toBeNull();
    expect(devSaveFolder({ [SAVE_PATH_ENV]: path.join("temp", "saves") }, false)).toBeNull();
  });
});

describe("autoSaveDialog", () => {
  it("answers with the suggested name in the folder, numbered when taken", async () => {
    const taken = new Set([
      path.join(FOLDER, "B1-calc-sheet.pdf"),
      path.join(FOLDER, "B1-calc-sheet (2).pdf"),
    ]);
    const dialog = autoSaveDialog(FOLDER, (p) => Promise.resolve(taken.has(p)));
    expect(await dialog({ defaultPath: path.join("C:", "Docs", "beams.csv") })).toEqual({
      canceled: false,
      filePath: path.join(FOLDER, "beams.csv"),
    });
    expect(
      (await dialog({ defaultPath: path.join("C:", "Docs", "B1-calc-sheet.pdf") })).filePath,
    ).toBe(path.join(FOLDER, "B1-calc-sheet (3).pdf"));
  });

  it("saves a calc sheet into the folder without a dialog", async () => {
    const written: [string, Uint8Array][] = [];
    const result = await savePdf(
      {
        showSaveDialog: autoSaveDialog(FOLDER, () => Promise.resolve(false)),
        writeFile: (p, data) => {
          written.push([p, data]);
          return Promise.resolve();
        },
        defaultDir: path.join("C:", "Users", "someone", "Documents"),
      },
      "B1-calc-sheet.pdf",
      PDF,
    );
    expect(result).toEqual({ saved: true, path: path.join(FOLDER, "B1-calc-sheet.pdf") });
    expect(written[0]?.[0]).toBe(path.join(FOLDER, "B1-calc-sheet.pdf"));
  });

  it("creates a new project in the folder and never overwrites one", async () => {
    const existing = path.join(FOLDER, "Office.mtsd");
    const exists = (p: string) => Promise.resolve(p === existing);
    const choice = await chooseNewProjectPath(
      {
        showOpenDialog: () => Promise.reject(new Error("not used")),
        showSaveDialog: autoSaveDialog(FOLDER, exists),
        exists,
        defaultDir: path.join("C:", "Docs"),
      },
      "Office",
    );
    expect(choice).toEqual({
      chosen: true,
      path: path.join(FOLDER, "Office (2).mtsd"),
      overwrite: false,
    });
  });
});
