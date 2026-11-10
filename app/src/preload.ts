// Runs sandboxed with contextIsolation on. Exposes only the engine connection to the renderer.
import { contextBridge, ipcRenderer } from "electron";

interface EngineConnection {
  port: number;
  token: string;
}

contextBridge.exposeInMainWorld("engine", {
  getConnection: (): Promise<EngineConnection | null> => ipcRenderer.invoke("engine:connection"),
});
