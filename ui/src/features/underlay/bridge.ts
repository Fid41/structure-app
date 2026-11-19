// The DXF underlay Open dialog through the Electron preload (app/src/preload.ts). The
// renderer passes the engine only paths that came from this dialog (spec 11 step 2).
export type DrawingChoice = { chosen: true; path: string } | { chosen: false };

export interface UnderlayFilesBridge {
  chooseDrawing(): Promise<DrawingChoice>;
}

declare global {
  interface Window {
    underlayFiles?: UnderlayFilesBridge;
  }
}

const NEEDS_DESKTOP = "Importing a drawing needs the desktop app";

/** Native Open dialog for a DXF (all files allowed, so a DWG gets the engine's guidance). */
export function chooseUnderlayDrawing(): Promise<DrawingChoice> {
  return Promise.resolve().then(() => {
    if (!window.underlayFiles) throw new Error(NEEDS_DESKTOP);
    return window.underlayFiles.chooseDrawing();
  });
}
