// Saving files through the Electron preload (app/src/preload.ts): the main process shows the
// native save dialog and writes the file. The renderer never touches the file system.
export type SavePdfResult = { saved: true; path: string } | { saved: false };

export interface FilesBridge {
  savePdf(name: string, bytes: Uint8Array): Promise<SavePdfResult>;
  saveCsv(name: string, bytes: Uint8Array): Promise<SavePdfResult>;
}

declare global {
  interface Window {
    files?: FilesBridge;
  }
}

/** Ask where to save the PDF and write it. Throws outside the desktop app. */
export async function savePdfFile(name: string, bytes: Uint8Array): Promise<SavePdfResult> {
  if (!window.files) throw new Error("Saving files needs the desktop app");
  return window.files.savePdf(name, bytes);
}

/** Ask where to save the CSV and write it. Throws outside the desktop app. */
export async function saveCsvFile(name: string, bytes: Uint8Array): Promise<SavePdfResult> {
  if (!window.files) throw new Error("Saving files needs the desktop app");
  return window.files.saveCsv(name, bytes);
}
