// The real file system for the settings file (main process), with the cross-process lock:
// shared by the recent list and the app settings, and by the tests that run two processes.
import { readFile, rename, writeFile } from "node:fs/promises";
import { fileLock } from "./settingsFile.js";

export function nodeSettingsFs(settingsPath: string) {
  return {
    readFile: (filePath: string) => readFile(filePath, "utf-8"),
    writeFile: (filePath: string, data: string) => writeFile(filePath, data, "utf-8"),
    rename,
    settingsPath,
    lock: fileLock,
  };
}
