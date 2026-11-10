import { app, BrowserWindow } from "electron";
import path from "node:path";

// Set by the dev workflow to load the Vite dev server instead of the built UI.
const devServerUrl = process.env["VITE_DEV_SERVER_URL"];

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

void app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  app.quit();
});
