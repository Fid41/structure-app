import { app, BrowserWindow, dialog, ipcMain, Menu, nativeTheme } from "electron";
import { readFileSync } from "node:fs";
import { access, writeFile } from "node:fs/promises";
import path from "node:path";
import { startEngine, type RunningEngine } from "./engine/launcher.js";
import { closeProject, type EngineConnection } from "./engine/process.js";
import {
  chooseNewProjectPath,
  chooseProjectToOpen,
  type ProjectDialogDeps,
} from "./files/projectDialogs.js";
import { saveCsv } from "./files/saveCsv.js";
import { DXF, ZIP, saveDrawingFile } from "./files/saveDrawingFiles.js";
import { savePdf } from "./files/savePdf.js";
import { chooseUnderlayDrawing } from "./files/underlayDialog.js";
import { appSettingsFrom, createAppSettingsStore, createSerial } from "./settings/appSettings.js";
import { autoSaveDialog, devSaveFolder } from "./files/devSaveDialog.js";
import { devUserDataFolder } from "./settings/devUserData.js";
import { nodeSettingsFs } from "./settings/nodeSettingsFs.js";
import { createRecentStore } from "./settings/recent.js";
import {
  chromeOptions,
  devShortcut,
  keepsNativeMenu,
  readOverlayColours,
} from "./window/chrome.js";

// Set by the dev workflow to load the Vite dev server instead of the built UI.
const devServerUrl = process.env["VITE_DEV_SERVER_URL"];
// dist/main.js → app/ → repo root.
const repoRoot = path.join(__dirname, "..", "..");

// Development only: a separate userData folder for test runs (settings/devUserData.ts).
const devUserData = devUserDataFolder(process.env, app.isPackaged);
if (devUserData) app.setPath("userData", devUserData);
// Development only: save dialogs answer with a path in this folder (files/devSaveDialog.ts).
const devSaves = devSaveFolder(process.env, app.isPackaged);

let engine: RunningEngine | null = null;

async function exists(filePath: string): Promise<boolean> {
  try {
    await access(filePath);
    return true;
  } catch {
    return false;
  }
}

function dialogDeps(window: BrowserWindow | null): ProjectDialogDeps {
  return {
    showOpenDialog: (options) =>
      window ? dialog.showOpenDialog(window, options) : dialog.showOpenDialog(options),
    showSaveDialog: devSaves
      ? autoSaveDialog(devSaves, exists)
      : (options) =>
          window ? dialog.showSaveDialog(window, options) : dialog.showSaveDialog(options),
    exists,
    defaultDir: app.getPath("documents"),
  };
}

function stopEngine(): void {
  engine?.stop();
}

async function launchEngine(): Promise<EngineConnection | null> {
  try {
    engine = await startEngine(repoRoot);
    return engine.connection;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    dialog.showErrorBox(
      "Engine not responding",
      `The calculation engine failed to start.\n\n${message}`,
    );
    return null;
  }
}

/** `dark`: the saved theme (app settings) is dark, or follows a dark Windows theme. */
function createWindow(dark: boolean): void {
  const window = new BrowserWindow({
    width: 1280,
    height: 800,
    ...chromeOptions(process.platform, dark),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  // The native menu's development keys (Ctrl+Shift+I, Ctrl+R), in development only.
  window.webContents.on("before-input-event", (event, input) => {
    const action = devShortcut(input, app.isPackaged);
    if (action === null) return;
    event.preventDefault();
    if (action === "devtools") window.webContents.toggleDevTools();
    else window.webContents.reload();
  });

  if (devServerUrl) {
    void window.loadURL(devServerUrl);
  } else {
    void window.loadFile(path.join(__dirname, "..", "..", "ui", "dist", "index.html"));
  }
}

// Kill the engine however the main process ends. A hard kill of this process is covered by the
// engine itself: it exits when its stdin pipe closes (--exit-on-stdin-close).
process.on("exit", stopEngine);
process.on("uncaughtException", (error) => {
  console.error(error);
  stopEngine();
  app.exit(1);
});
// On quit, first let the engine save pending changes and release the project lock (up to
// CLOSE_PROJECT_TIMEOUT_MS), then stop it. Closing the last window quits the app.
let projectClosed = false;
app.on("before-quit", (event) => {
  if (projectClosed || !engine) {
    stopEngine();
    return;
  }
  event.preventDefault();
  projectClosed = true;
  void closeProject(engine.connection).finally(() => {
    stopEngine();
    app.quit();
  });
});
app.on("window-all-closed", () => {
  app.quit();
});

void app.whenReady().then(() => {
  // No File/Edit/View/Window menu on Windows and Linux: the File button replaces it.
  if (!keepsNativeMenu(process.platform)) Menu.setApplicationMenu(null);
  // Start the engine and open the window together; the renderer waits on this promise.
  const engineReady = launchEngine();
  ipcMain.handle("engine:connection", () => engineReady);
  const saveDeps = (sender: Electron.WebContents) => {
    const window = BrowserWindow.fromWebContents(sender);
    return {
      showSaveDialog: devSaves
        ? autoSaveDialog(devSaves, exists)
        : (options: Electron.SaveDialogOptions) =>
            window ? dialog.showSaveDialog(window, options) : dialog.showSaveDialog(options),
      writeFile: (filePath: string, data: Uint8Array) => writeFile(filePath, data),
      defaultDir: app.getPath("documents"),
    };
  };
  ipcMain.handle("file:save-pdf", (event, name: unknown, bytes: unknown) =>
    savePdf(saveDeps(event.sender), name, bytes),
  );
  ipcMain.handle("file:save-csv", (event, name: unknown, bytes: unknown) =>
    saveCsv(saveDeps(event.sender), name, bytes),
  );
  ipcMain.handle("file:save-dxf", (event, name: unknown, bytes: unknown) =>
    saveDrawingFile(DXF, saveDeps(event.sender), name, bytes),
  );
  ipcMain.handle("file:save-zip", (event, name: unknown, bytes: unknown) =>
    saveDrawingFile(ZIP, saveDeps(event.sender), name, bytes),
  );
  ipcMain.handle("project:open-dialog", (event, purpose: unknown) =>
    chooseProjectToOpen(dialogDeps(BrowserWindow.fromWebContents(event.sender)), purpose),
  );
  ipcMain.handle("underlay:open-dialog", (event) =>
    chooseUnderlayDrawing(dialogDeps(BrowserWindow.fromWebContents(event.sender))),
  );
  ipcMain.handle("project:new-dialog", (event, name: unknown, purpose: unknown) =>
    chooseNewProjectPath(dialogDeps(BrowserWindow.fromWebContents(event.sender)), name, purpose),
  );
  // The overlay's colours follow the renderer's theme (Windows / Linux only).
  ipcMain.handle("window:set-overlay", (event, colours: unknown) => {
    const window = BrowserWindow.fromWebContents(event.sender);
    const checked = readOverlayColours(colours);
    if (!window || !checked || keepsNativeMenu(process.platform)) return false;
    window.setTitleBarOverlay(checked);
    return true;
  });
  ipcMain.handle("app:quit", () => app.quit());
  const settingsPath = path.join(app.getPath("userData"), "app-settings.json");
  const serial = createSerial(); // the recent list and the app settings share the file
  const settingsFs = nodeSettingsFs(settingsPath); // with the cross-process lock
  const recent = createRecentStore({
    ...settingsFs,
    exists,
    now: () => new Date(),
    caseInsensitive: process.platform === "win32",
    serial,
  });
  // Read once now, so the preload can hand them over synchronously (no theme flash).
  let settingsText: string | null = null;
  try {
    settingsText = readFileSync(settingsPath, "utf-8");
  } catch {
    // first run: the defaults
  }
  const appSettings = createAppSettingsStore(
    { ...settingsFs, serial },
    appSettingsFrom(settingsText),
  );
  ipcMain.on("app-settings:get", (event) => {
    event.returnValue = appSettings.current();
  });
  ipcMain.handle("app-settings:set", (_event, patch: unknown) => appSettings.update(patch));
  ipcMain.handle("recent:list", () => recent.list());
  ipcMain.handle("recent:add", (_event, filePath: unknown, name: unknown) =>
    recent.add(filePath, name),
  );
  ipcMain.handle("recent:remove", (_event, filePath: unknown) => recent.remove(filePath));
  const theme = appSettings.current().theme;
  createWindow(theme === "dark" || (theme === "system" && nativeTheme.shouldUseDarkColors));
});
