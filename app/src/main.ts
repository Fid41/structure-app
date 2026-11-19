import { app, BrowserWindow, dialog, ipcMain } from "electron";
import { access, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import { startEngine, type RunningEngine } from "./engine/launcher.js";
import { closeProject, type EngineConnection } from "./engine/process.js";
import {
  chooseNewProjectPath,
  chooseProjectToOpen,
  type ProjectDialogDeps,
} from "./files/projectDialogs.js";
import { savePdf } from "./files/savePdf.js";
import { chooseUnderlayDrawing } from "./files/underlayDialog.js";
import { createRecentStore } from "./settings/recent.js";

// Set by the dev workflow to load the Vite dev server instead of the built UI.
const devServerUrl = process.env["VITE_DEV_SERVER_URL"];
// dist/main.js → app/ → repo root.
const repoRoot = path.join(__dirname, "..", "..");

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
    showSaveDialog: (options) =>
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

function createWindow(): void {
  const window = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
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
  // Start the engine and open the window together; the renderer waits on this promise.
  const engineReady = launchEngine();
  ipcMain.handle("engine:connection", () => engineReady);
  ipcMain.handle("file:save-pdf", (event, name: unknown, bytes: unknown) => {
    const window = BrowserWindow.fromWebContents(event.sender);
    return savePdf(
      {
        showSaveDialog: (options) =>
          window ? dialog.showSaveDialog(window, options) : dialog.showSaveDialog(options),
        writeFile: (filePath, data) => writeFile(filePath, data),
        defaultDir: app.getPath("documents"),
      },
      name,
      bytes,
    );
  });
  ipcMain.handle("project:open-dialog", (event, purpose: unknown) =>
    chooseProjectToOpen(dialogDeps(BrowserWindow.fromWebContents(event.sender)), purpose),
  );
  ipcMain.handle("underlay:open-dialog", (event) =>
    chooseUnderlayDrawing(dialogDeps(BrowserWindow.fromWebContents(event.sender))),
  );
  ipcMain.handle("project:new-dialog", (event, name: unknown) =>
    chooseNewProjectPath(dialogDeps(BrowserWindow.fromWebContents(event.sender)), name),
  );
  const recent = createRecentStore({
    readFile: (filePath) => readFile(filePath, "utf-8"),
    writeFile: (filePath, data) => writeFile(filePath, data, "utf-8"),
    rename,
    exists,
    settingsPath: path.join(app.getPath("userData"), "app-settings.json"),
    now: () => new Date(),
    caseInsensitive: process.platform === "win32",
  });
  ipcMain.handle("recent:list", () => recent.list());
  ipcMain.handle("recent:add", (_event, filePath: unknown, name: unknown) =>
    recent.add(filePath, name),
  );
  ipcMain.handle("recent:remove", (_event, filePath: unknown) => recent.remove(filePath));
  createWindow();
});
