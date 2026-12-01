// Save CSV bytes from the renderer through the native save dialog (spec 17 step 4, 17b-2),
// as savePdf: the dialog and file system are passed in so the rules can be tested.
import path from "node:path";
import {
  UNSAFE,
  type SavePdfDeps as SaveFileDeps,
  type SavePdfResult as SaveFileResult,
} from "./savePdf.js";

const FALLBACK_NAME = "column-loads.csv";
const BOM = [0xef, 0xbb, 0xbf];

/** True when `bytes` is a Uint8Array starting with the UTF-8 BOM the engine writes. */
export function isCsv(bytes: unknown): bytes is Uint8Array {
  return bytes instanceof Uint8Array && BOM.every((b, i) => bytes[i] === b);
}

/** A plain file name ending in .csv: no folders, no characters Windows rejects. */
export function safeCsvName(name: unknown): string {
  if (typeof name !== "string") return FALLBACK_NAME;
  const base = name.replace(UNSAFE, "-").replace(/^[.\s]+|[.\s]+$/g, "");
  if (!base) return FALLBACK_NAME;
  return base.toLowerCase().endsWith(".csv") ? base : `${base}.csv`;
}

/** Ask where to save, then write the bytes. Throws if the bytes are not the engine's CSV. */
export async function saveCsv(
  deps: SaveFileDeps,
  name: unknown,
  bytes: unknown,
): Promise<SaveFileResult> {
  if (!isCsv(bytes)) throw new Error("Refused to save: the data is not a CSV file");
  const choice = await deps.showSaveDialog({
    title: "Save column loads",
    defaultPath: path.join(deps.defaultDir, safeCsvName(name)),
    filters: [{ name: "CSV", extensions: ["csv"] }],
  });
  if (choice.canceled || !choice.filePath) return { saved: false };
  await deps.writeFile(choice.filePath, bytes);
  return { saved: true, path: choice.filePath };
}
