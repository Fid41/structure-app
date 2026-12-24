// Save a drawing's DXF, or several drawings' DXFs in a .zip, through the native save dialog
// (spec 26 step 3, unit 6.6), as savePdf: bytes refused unless they start as the engine's
// files do; the dialog and file system are passed in so the rules can be tested.
import path from "node:path";
import {
  UNSAFE,
  type SavePdfDeps as SaveFileDeps,
  type SavePdfResult as SaveFileResult,
} from "./savePdf.js";

interface FileKind {
  extension: string;
  filter: string;
  title: string;
  fallback: string;
  /** True when the bytes start as the engine's file of this kind does. */
  accepts: (bytes: Uint8Array) => boolean;
}

const startsWith = (bytes: Uint8Array, start: readonly number[]) =>
  start.every((b, i) => bytes[i] === b);

/** An ASCII DXF as ezdxf writes it: group code 0, then SECTION. */
const DXF_START = [...new TextEncoder().encode("  0\nSECTION")];
/** A zip's local file header. */
const ZIP_START = [0x50, 0x4b, 0x03, 0x04];

export const DXF: FileKind = {
  extension: "dxf",
  filter: "DXF drawing",
  title: "Save drawing as DXF",
  fallback: "drawing.dxf",
  accepts: (bytes) => startsWith(bytes, DXF_START),
};

export const ZIP: FileKind = {
  extension: "zip",
  filter: "ZIP archive",
  title: "Save drawings as DXF (ZIP)",
  fallback: "drawings.zip",
  accepts: (bytes) => startsWith(bytes, ZIP_START),
};

/** A plain file name with the kind's extension: no folders, no characters Windows rejects. */
export function safeName(kind: FileKind, name: unknown): string {
  if (typeof name !== "string") return kind.fallback;
  const base = name.replace(UNSAFE, "-").replace(/^[.\s]+|[.\s]+$/g, "");
  if (!base) return kind.fallback;
  return base.toLowerCase().endsWith(`.${kind.extension}`) ? base : `${base}.${kind.extension}`;
}

/** Ask where to save, then write the bytes. Throws if they are not the engine's file. */
export async function saveDrawingFile(
  kind: FileKind,
  deps: SaveFileDeps,
  name: unknown,
  bytes: unknown,
): Promise<SaveFileResult> {
  if (!(bytes instanceof Uint8Array) || !kind.accepts(bytes)) {
    throw new Error(`Refused to save: the data is not a ${kind.extension.toUpperCase()} file`);
  }
  const choice = await deps.showSaveDialog({
    title: kind.title,
    defaultPath: path.join(deps.defaultDir, safeName(kind, name)),
    filters: [{ name: kind.filter, extensions: [kind.extension] }],
  });
  if (choice.canceled || !choice.filePath) return { saved: false };
  await deps.writeFile(choice.filePath, bytes);
  return { saved: true, path: choice.filePath };
}
