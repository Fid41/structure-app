// Save PDF bytes from the renderer through the native save dialog (spec 06 step 3b). The
// dialog and file system are passed in so the rules can be tested without Electron.
import path from "node:path";

export interface SaveDialogOptions {
  title: string;
  defaultPath: string;
  filters: { name: string; extensions: string[] }[];
}

export interface SavePdfDeps {
  showSaveDialog(options: SaveDialogOptions): Promise<{ canceled: boolean; filePath?: string }>;
  writeFile(filePath: string, data: Uint8Array): Promise<void>;
  /** Folder the dialog opens in, e.g. the user's Documents folder. */
  defaultDir: string;
}

export type SavePdfResult = { saved: true; path: string } | { saved: false };

const PDF_MAGIC = "%PDF-";
const FALLBACK_NAME = "calc-sheet.pdf";
// Characters Windows does not allow in file names, plus control characters.
// eslint-disable-next-line no-control-regex -- control characters are what this removes
export const UNSAFE = /[<>:"/\\|?*\u0000-\u001f]/g;

/** True when `bytes` is a Uint8Array that starts like a PDF file. */
export function isPdf(bytes: unknown): bytes is Uint8Array {
  if (!(bytes instanceof Uint8Array) || bytes.length < PDF_MAGIC.length) return false;
  return [...PDF_MAGIC].every((char, i) => bytes[i] === char.charCodeAt(0));
}

/** A plain file name ending in .pdf: no folders, no characters Windows rejects. */
export function safePdfName(name: unknown): string {
  if (typeof name !== "string") return FALLBACK_NAME;
  const base = name.replace(UNSAFE, "-").replace(/^[.\s]+|[.\s]+$/g, "");
  if (!base) return FALLBACK_NAME;
  return base.toLowerCase().endsWith(".pdf") ? base : `${base}.pdf`;
}

/** Ask where to save, then write the bytes. Throws if the bytes are not a PDF. */
export async function savePdf(
  deps: SavePdfDeps,
  name: unknown,
  bytes: unknown,
): Promise<SavePdfResult> {
  if (!isPdf(bytes)) throw new Error("Refused to save: the data is not a PDF file");
  const choice = await deps.showSaveDialog({
    title: "Save calc sheet",
    defaultPath: path.join(deps.defaultDir, safePdfName(name)),
    filters: [{ name: "PDF", extensions: ["pdf"] }],
  });
  if (choice.canceled || !choice.filePath) return { saved: false };
  await deps.writeFile(choice.filePath, bytes);
  return { saved: true, path: choice.filePath };
}
