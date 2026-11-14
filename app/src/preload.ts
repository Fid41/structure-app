// Runs sandboxed with contextIsolation on. Exposes only the engine connection and saving a PDF
// (through the native save dialog in the main process) to the renderer.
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
