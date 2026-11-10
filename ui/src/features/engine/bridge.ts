// The engine connection exposed by the Electron preload (app/src/preload.ts) via contextBridge.
export interface EngineConnection {
  port: number;
  token: string;
}

export interface EngineBridge {
  getConnection(): Promise<EngineConnection | null>;
}

declare global {
  interface Window {
    engine?: EngineBridge;
  }
}

/** The engine's port and token, or null outside Electron or if the engine failed to start. */
export async function getEngineConnection(): Promise<EngineConnection | null> {
  return window.engine ? window.engine.getConnection() : null;
}
