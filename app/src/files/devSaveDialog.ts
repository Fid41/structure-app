// Development and test only (founder, 2026-12-04): STRUCTURE_APP_SAVE_PATH_DIR=<folder>
// makes every save dialog (calc sheet PDF, CSV, new project, Save As) answer at once with a
// path in that folder instead of showing the native dialog, so a real-app check never has to
// drive an OS window. The file name is the one the dialog would suggest; an existing file is
// never overwritten ("name (2).pdf"). Ignored in a packaged app, and unless the folder is an
// absolute path.
import path from "node:path";

export const SAVE_PATH_ENV = "STRUCTURE_APP_SAVE_PATH_DIR";
const MAX_COPIES = 1000;

export function devSaveFolder(
  env: Record<string, string | undefined>,
  isPackaged: boolean,
): string | null {
  const folder = env[SAVE_PATH_ENV]?.trim();
  if (isPackaged || !folder || !path.isAbsolute(folder)) return null;
  return folder;
}

/** A save dialog that never shows: the suggested name in `folder`, numbered if taken. */
export function autoSaveDialog(
  folder: string,
  exists: (filePath: string) => Promise<boolean>,
): (options: { defaultPath?: string }) => Promise<{ canceled: false; filePath: string }> {
  return async (options) => {
    const name = path.basename(options.defaultPath ?? "") || "file";
    const ext = path.extname(name);
    const stem = name.slice(0, name.length - ext.length);
    for (let n = 1; n <= MAX_COPIES; n++) {
      const filePath = path.join(folder, n === 1 ? name : `${stem} (${n})${ext}`);
      if (!(await exists(filePath))) return { canceled: false, filePath };
    }
    throw new Error(`No free file name for ${name} in ${folder}`);
  };
}
