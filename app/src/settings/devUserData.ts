// Development only (founder, 2026-11-29): STRUCTURE_APP_USER_DATA=<folder> makes Electron
// keep its userData (app settings, recent projects, window state) in that folder, so a test
// run of the app never touches the developer's own settings or open projects. Ignored in a
// packaged app, and unless the folder is an absolute path.
import path from "node:path";

export const USER_DATA_ENV = "STRUCTURE_APP_USER_DATA";

export function devUserDataFolder(
  env: Record<string, string | undefined>,
  isPackaged: boolean,
): string | null {
  const folder = env[USER_DATA_ENV]?.trim();
  if (isPackaged || !folder || !path.isAbsolute(folder)) return null;
  return folder;
}
