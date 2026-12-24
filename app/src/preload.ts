// Runs sandboxed with contextIsolation on. Exposes only the engine connection, saving a PDF,
// CSV, DXF or ZIP, the project Open/Save dialogs, the recent-projects list, the DXF underlay Open dialog and the
// window chrome (overlay colours, quit) (all handled in the main process) to the renderer.
import { contextBridge, ipcRenderer } from "electron";

interface EngineConnection {
  port: number;
  token: string;
}

contextBridge.exposeInMainWorld("engine", {
  getConnection: (): Promise<EngineConnection | null> => ipcRenderer.invoke("engine:connection"),
});

type SavePdfResult = { saved: true; path: string } | { saved: false };

contextBridge.exposeInMainWorld("files", {
  savePdf: (name: string, bytes: Uint8Array): Promise<SavePdfResult> =>
    ipcRenderer.invoke("file:save-pdf", name, bytes),
  saveCsv: (name: string, bytes: Uint8Array): Promise<SavePdfResult> =>
    ipcRenderer.invoke("file:save-csv", name, bytes),
  saveDxf: (name: string, bytes: Uint8Array): Promise<SavePdfResult> =>
    ipcRenderer.invoke("file:save-dxf", name, bytes),
  saveZip: (name: string, bytes: Uint8Array): Promise<SavePdfResult> =>
    ipcRenderer.invoke("file:save-zip", name, bytes),
});

type OpenChoice = { chosen: true; path: string } | { chosen: false };
type NewChoice = { chosen: true; path: string; overwrite: boolean } | { chosen: false };
interface RecentItem {
  path: string;
  name: string;
  opened_at: string;
  missing: boolean;
}

contextBridge.exposeInMainWorld("projectFiles", {
  chooseToOpen: (purpose: "open" | "recover"): Promise<OpenChoice> =>
    ipcRenderer.invoke("project:open-dialog", purpose),
  chooseNew: (name: string, purpose: "create" | "save-as" = "create"): Promise<NewChoice> =>
    ipcRenderer.invoke("project:new-dialog", name, purpose),
  recent: {
    list: (): Promise<RecentItem[]> => ipcRenderer.invoke("recent:list"),
    add: (path: string, name: string): Promise<RecentItem[]> =>
      ipcRenderer.invoke("recent:add", path, name),
    remove: (path: string): Promise<RecentItem[]> => ipcRenderer.invoke("recent:remove", path),
  },
});

// The window chrome (Windows / Linux): overlay colours follow the theme; Exit from the File menu.
contextBridge.exposeInMainWorld("appWindow", {
  platform: process.platform,
  setOverlay: (colours: { color: string; symbolColor: string }): Promise<boolean> =>
    ipcRenderer.invoke("window:set-overlay", colours),
  quit: (): Promise<void> => ipcRenderer.invoke("app:quit"),
});

// App settings (unit 3.5g-3): read synchronously here, before the page renders, so the
// theme never flashes; changes go back to the main process, which writes the file.
contextBridge.exposeInMainWorld("appSettings", {
  initial: ipcRenderer.sendSync("app-settings:get") as unknown,
  set: (patch: unknown): Promise<unknown> => ipcRenderer.invoke("app-settings:set", patch),
});

contextBridge.exposeInMainWorld("underlayFiles", {
  chooseDrawing: (): Promise<OpenChoice> => ipcRenderer.invoke("underlay:open-dialog"),
});
