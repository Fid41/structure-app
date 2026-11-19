// Runs sandboxed with contextIsolation on. Exposes only the engine connection, saving a PDF,
// the project Open/Save dialogs, the recent-projects list and the DXF underlay Open dialog
// (all handled in the main process) to the renderer.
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
  chooseNew: (name: string): Promise<NewChoice> => ipcRenderer.invoke("project:new-dialog", name),
  recent: {
    list: (): Promise<RecentItem[]> => ipcRenderer.invoke("recent:list"),
    add: (path: string, name: string): Promise<RecentItem[]> =>
      ipcRenderer.invoke("recent:add", path, name),
    remove: (path: string): Promise<RecentItem[]> => ipcRenderer.invoke("recent:remove", path),
  },
});

contextBridge.exposeInMainWorld("underlayFiles", {
  chooseDrawing: (): Promise<OpenChoice> => ipcRenderer.invoke("underlay:open-dialog"),
});
